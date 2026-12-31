"""Schedule paired conversations and track their cost and progress."""

import argparse
import fcntl
import hashlib
import json
import math
import os
import random
import time
from collections import Counter
from importlib import import_module
from pathlib import Path

from . import arms_v2, question_v2, reply_v2
from . import run_v2 as runner

ARMS = ("web", "web+calculator")
ENDED = ("done", "failed")
DAY = 86400


def questions(path):
    rows = json.loads(path.read_text())
    homes = {r["id"]: runner.from_entry(r) for r in rows}
    if len(homes) != len(rows):
        raise ValueError("Repeated home id")
    return homes


def identity(question):
    return question_v2.identity(*question, reply_v2.INSTRUCTIONS)


def plan(homes, models, seed, out, answers):
    names = json.loads(answers.read_text())
    if not isinstance(names, dict) or set(names) != set(models):
        raise ValueError("Expected answers for exactly the planned models")
    for model, allowed in names.items():
        if (
            not isinstance(allowed, list)
            or not allowed
            or not all(isinstance(name, str) and name.strip() for name in allowed)
        ):
            raise ValueError(f"Expected a nonempty list of answers for {model}")
    rng = random.Random(seed)
    rows = [
        dict(id=k, identity=identity(q), first={}) for k, q in questions(homes).items()
    ]
    rng.shuffle(rows)
    for model in models:
        for i in range(0, len(rows), 10):
            block = rows[i : i + 10]
            order = list(ARMS) * (len(block) // 2)
            if len(block) % 2:
                order.append(rng.choice(ARMS))
            rng.shuffle(order)
            for row, arm in zip(block, order):
                row["first"][model] = arm
    with out.open("x") as stream:
        json.dump(dict(seed=seed, models=models, homes=rows, answers=names), stream)


def events(path):
    if not path.exists():
        return []
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.endswith("\n")]


def append(path, event):
    # Unix timestamps are UTC. Drop a torn last line before resuming.
    with path.open("a+b") as stream:
        end = stream.tell()
        while end:
            stream.seek(end - 1)
            if stream.read(1) == b"\n":
                break
            end -= 1
        stream.truncate(end)
        stream.write((json.dumps(event) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())


def spending(folder):
    for path in folder.glob("*.json"):
        record = json.loads(path.read_text())
        for call in record["calls"]:
            reserve = call.get("usage", {}).get("total_cost_usd") is None
            yield record["arm"], runner._charge(call), reserve


def cause(call):
    """Why a call brought no reply that can be read, or None."""
    error, detail = call.get("error"), call.get("detail") or ""
    if not error:
        return "unreadable" if call.get("finish") == "unreadable reply" else None
    if error == "failed":
        rate = detail and detail.get("code") == "rate_limit_exceeded"
        return "rate" if rate else "server"
    if error == "unknown":
        if not detail:
            return "stopped"  # Our own program broke off.
        if "Timeout" in detail:
            return "time"
        return "unreadable" if detail.endswith("DecodingError") else "connection"
    if error == "HTTP 429":
        return "rate"
    if error == "HTTP 409" or error.startswith("HTTP 5"):
        return "server"
    if error.endswith(("ConnectError", "ConnectionRefusedError", "Timeout")):
        return "connection"
    return "window" if error == arms_v2.FULL else "other"


def errors(calls):
    """The errors since the last reply. All of them are of one request."""
    found = []
    for call in reversed(calls):
        if "error" not in call:
            break
        found.append(call["error"])
    return found


def outcome(record, waits, tested):
    if record.get("done"):
        return "done", None
    since = errors(record["calls"])
    if not since:
        return "failed", record["failed"]
    if since[0] == "unknown":
        # Nobody knows whether these were answered, so there is one more and no third.
        return ("failed", "lost") if since.count("unknown") > 1 else ("again", None)
    if since[0] == arms_v2.FULL:
        return "failed", since[0]
    if not record["calls"][-1]["retry"]:
        # Somebody has to look. A new start first tries a made-up home. If that goes
        # well and the same refusal comes right after it, it isn't the account.
        own = tested and since[:2].count(since[0]) > 1
        return ("failed", "request") if own else ("stopped", None)
    return ("failed", "provider") if waits >= 3 else ("waiting", None)


def next_job(jobs, latest, now, sleep):
    """A lost or refused request first, then the second conversation of a pair, then
    whoever has waited long enough, then somebody new."""
    states = [latest.get(job, {}).get("state") for job in jobs]
    for state in ("again", "stopped"):
        if state in states:
            return jobs[states.index(state)]
    for i in range(0, len(jobs), 2):
        if states[i] in ENDED and not states[i + 1]:
            return jobs[i + 1]
    new = jobs[states.index(None)] if None in states else None
    waiting = [job for job, state in zip(jobs, states) if state == "waiting"]
    first = min(waiting, key=lambda job: latest[job]["due"], default=None)
    if not first or (new and latest[first]["due"] > now()):
        return new
    if (delay := latest[first]["due"] - now()) > 0:
        sleep(delay)
    return first


def conversation(question, key, folder, send, budget, calculator, previous, allowed):
    # The runner can finish just before the driver logs the outcome.
    saved = folder / (runner._stem(key) + ".json")
    again = previous.get("state") == "again"
    if (pending := saved.with_suffix(".pending")).exists():
        runner._recover(pending)
    if saved.exists():
        record = json.loads(saved.read_text())
        fresh = len(record["calls"]) > previous.get("calls", 0)
        again = again and not fresh
        if record.get("done") or (fresh and record.get("failed")):
            return record
    return runner.run(
        [question],
        [key["model"]],
        folder,
        send,
        budget,
        again=again,
        accept_name=allowed,
        arm=key["arm"],
        calculator=calculator,
    )[0]


def check_answers(record, allowed, key):
    for call in record["calls"]:
        # From the reply itself, because one that can't be read has a name too.
        raw = call.get("raw")
        raw = raw if isinstance(raw, dict) else {}
        name = raw.get("modelVersion") or raw.get("model")
        if "raw" in call and name not in allowed:
            raise ValueError(
                f"{key['model']} {key['home']} {key['arm']} answered by {name!r}"
            )


def approvals(approved, model, history, path, now):
    entries = json.loads(approved.read_text()) if approved is not None else []
    fields = ("model", "name", "date", "page")
    if not isinstance(entries, list) or not all(
        isinstance(e, dict)
        and all(isinstance(e.get(k), str) and e[k].strip() for k in fields)
        for e in entries
    ):
        raise ValueError("Expected a list of approvals with model, name, date and page")
    current = [e for e in entries if e["model"] == model]
    logged = [e["approval"] for e in history if "approval" in e]
    for entry in logged:
        if entry not in current:
            raise ValueError(f"Missing logged approval for {model}: {entry['name']}")
    for entry in current:
        if entry not in logged:
            append(path, dict(time=now(), approval=entry))
            logged.append(entry)
    return [e["name"] for e in current]


def run(schedule, homes, model, out, *args, approved=None, **options):
    """Hold the model's conversations until the design is done or somebody is needed."""
    models = json.loads(schedule.read_bytes())["models"]
    if model not in models or ".." in Path(model).parts or model[:1] == "/":
        raise ValueError("Model does not match the schedule")
    root = out / model
    root.mkdir(parents=True, exist_ok=True)
    directory = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _run(schedule, homes, model, root, *args, approved=approved, **options)
    except BlockingIOError as exc:
        raise ValueError(f"Another program runs {model}") from exc
    finally:
        os.close(directory)


def _run(
    schedule,
    homes,
    model,
    root,
    limit,
    probe,
    calculator,
    stop_after=None,
    send=runner._send,
    now=time.time,
    sleep=time.sleep,
    approved=None,
):
    data = schedule.read_bytes()
    study = json.loads(data)
    pool = questions(homes)
    rows = study["homes"]
    if stop_after is not None and stop_after < 0:
        raise ValueError("The number of homes must be nonnegative")
    if {r["id"]: r["identity"] for r in rows} != {
        k: identity(q) for k, q in pool.items()
    }:
        raise ValueError("Homes do not match the schedule")
    (sample,) = questions(probe).values()
    path = root / "events.jsonl"
    records = root / "records"
    history = events(path)
    header = dict(
        schedule=hashlib.sha256(data).hexdigest(),
        model=model,
        calculator=calculator.version,
    )
    if history:
        for key, value in header.items():
            if history[0][key] != value:
                raise ValueError(f"Saved {key} differs")
    else:
        append(path, dict(header, time=now()))
    allowed = study["answers"][model] + approvals(approved, model, history, path, now)

    jobs = [
        (r["id"], arm)
        for r in rows[:stop_after]
        for arm in sorted(ARMS, key=lambda a: a != r["first"][model])
    ]
    latest, streak, waits = {}, set(), Counter()
    paused = None
    probes = 0
    last_probe = {}
    probe_cost = 0
    begun = now()
    at_once = False

    def remember(event):
        nonlocal paused, probes, probe_cost, last_probe, at_once
        state = event["state"]
        at_once = state in ("again", "stopped")
        if event.get("probe"):
            last_probe = event
            if state != "again":
                probes += 1
                probe_cost += event["spent"]
            if state == "done":
                paused = None
                streak.clear()
            return
        job = event["home"], event["arm"]
        latest[job] = event
        if state == "waiting":
            waits[job] += 1
        if state == "waiting" or (
            state == "failed" and event["reason"] in ("lost", "provider")
        ):
            streak.add(job)
            if len(streak) == 3:
                paused = event["time"]
        elif state == "stopped":
            paused = event["time"]
        elif state != "again":
            streak.clear()

    for event in history[1:]:
        if "approval" not in event:
            remember(event)
    spent = sum(e["spent"] for e in latest.values())
    charged = sum(cost for _, cost, _ in spending(records))
    probe_folder = root / "probe" / str(probes + 1)
    charged += sum(cost for _, cost, _ in spending(probe_folder))
    if not math.isfinite(limit) or limit < charged + probe_cost:
        raise ValueError("Dollar limit is below spending or invalid")
    tested = False  # Whether a good test came just before.
    while any(latest.get(job, {}).get("state") not in ENDED for job in jobs):
        if (
            not tested
            and paused is None
            and any(latest.get(job, {}).get("state") == "stopped" for job in jobs)
        ):
            paused, at_once = now(), True
        testing = paused is not None
        if testing:
            previous = last_probe if last_probe.get("state") == "again" else {}
            due = max(paused, last_probe.get("time", 0)) + (0 if at_once else 900)
            folder = root / "probe" / str(probes + 1)
            # With search and the calculator, so that both kinds of request are tried.
            question, arm, budget = sample, ARMS[1], limit - spent - probe_cost
            # A day of trying, counted again from every start.
            end = max(paused, begun) + DAY
            sleep(max(0, min(due, end) - now()))
            if now() >= end:
                raise ValueError("Model paused for 24 hours. A new start goes on.")
        else:
            home, arm = job = next_job(jobs, latest, now, sleep)
            question, folder, budget = pool[home], records, limit - probe_cost
            previous = latest.get(job, {})
        key = dict(model=model, home=question[0].id, arm=arm)
        try:
            record = conversation(
                question, key, folder, send, budget, calculator, previous, allowed
            )
        except ValueError as exc:
            raise ValueError(f"{model} {key['home']} {arm}: {exc}") from exc
        check_answers(record, allowed, key)
        # Only what was refused before goes out right after the test. Whoever waited
        # may have slept for an hour in between.
        tested = tested and previous.get("state") == "stopped"
        state, reason = outcome(record, 0 if testing else waits[job], tested)
        cost = record["spent"]
        if testing:
            if state == "done" and not record["answers"]:
                state, reason = "failed", "no answer"
            cost = sum(
                runner._charge(c)
                for c in record["calls"]
                if c.get("usage", {}).get("total_cost_usd") is not None
                or (not c.get("retry") and not c.get("error", "").startswith("HTTP"))
            )
        # A test that an earlier start saved and didn't log is an old one.
        tested = testing and state == "done" and record["calls"][-1]["started"] >= begun
        stamp = now()
        event = dict(
            key,
            time=stamp,
            state=state,
            reason=reason,
            probe=testing,
            due=stamp + (3600 if state == "waiting" else 0),
            calls=len(record["calls"]),
            spent=cost,
        )
        append(path, event)
        if not testing:
            spent += record["spent"] - previous.get("spent", 0)
        remember(event)
        if state == "stopped":
            call = record["calls"][-1]
            words = f"{call['error']} {call.get('detail') or ''}"[:300]
            raise ValueError(f"Check the account, then start again: {words}")


def status(schedule, out):
    study = json.loads(schedule.read_text())
    planned = len(study["homes"])
    print("model condition planned finished failed waiting dollars reserves", end=" ")
    print("per_home_with_reserves remaining_with_reserves", end=" ")
    print("per_home_without_reserves remaining_without_reserves")
    for model in study["models"]:
        root = out / model
        log = [e for e in events(root / "events.jsonl")[1:] if "approval" not in e]
        costs = list(spending(root / "records"))
        probes = [e for e in log if e["probe"]]
        if probes:
            spent = sum(e["spent"] for e in probes if e["state"] != "again")
            print(model, "probes", len(probes), "dollars", spent)
        for arm in ARMS:
            latest = {e["home"]: e for e in log if not e["probe"] and e["arm"] == arm}
            states = Counter(e["state"] for e in latest.values())
            failures = Counter(e["reason"] for e in latest.values() if e["reason"])
            spent = sum(c for a, c, _ in costs if a == arm)
            held = sum(c for a, c, reserve in costs if a == arm and reserve)
            ended = states["done"] + states["failed"]
            rate = spent / ended if ended else None
            paid = (spent - held) / ended if ended else None
            print(
                model,
                arm,
                planned,
                states["done"],
                json.dumps(failures),
                states["waiting"] + states["again"] + states["stopped"],
                spent,
                held,
                rate,
                rate * (planned - ended) if ended else None,
                paid,
                paid * (planned - ended) if ended else None,
            )


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    for action in (plan, run, status):
        sub = commands.add_parser(action.__name__)
        sub.set_defaults(action=action)
        sub.add_argument("--out", type=Path, required=True)
        if action != plan:
            sub.add_argument("--schedule", type=Path, required=True)
        if action != status:
            sub.add_argument("--homes", type=Path, required=True)
        if action == plan:
            sub.add_argument("--answers", type=Path, required=True)
            sub.add_argument("--models", nargs="+", required=True)
            sub.add_argument("--seed", type=int, required=True)
        if action == run:
            sub.add_argument("--model", required=True)
            sub.add_argument("--approved", type=Path)
            sub.add_argument("--limit", type=float, required=True)
            sub.add_argument("--probe", type=Path, required=True)
            sub.add_argument("--calculator", required=True)
            sub.add_argument("--stop-after", type=int)
    args = vars(parser.parse_args(argv))
    action = args.pop("action")
    try:
        if action == run:
            module, name = args["calculator"].split(":", 1)
            args["calculator"] = getattr(import_module(module), name)
        action(**args)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
