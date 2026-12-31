"""Schedule paired conversations and track their cost and progress."""

import argparse
import hashlib
import json
import math
import os
import random
import time
from collections import Counter
from importlib import import_module
from pathlib import Path

from . import question_v2, reply_v2
from . import run_v2 as runner

ARMS = ("web", "web+calculator")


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


def outcome(record, waits):
    if record.get("done"):
        return "done", None
    calls = record["calls"]
    last = calls[-1]
    error = last.get("error")
    if not error:
        return "failed", record["failed"]
    if error == "unknown":
        if any(
            c.get("error") == error and c["request"] == last["request"]
            for c in calls[:-1]
        ):
            return "failed", "time"
        return "again", None
    if not last["retry"]:
        raise ValueError(f"Check the account or request before restarting: {error}")
    return ("failed", "provider") if waits >= 3 else ("waiting", None)


def next_job(jobs, latest, now, sleep):
    new = None
    due = math.inf
    for job in jobs:
        event = latest.get(job)
        if not event:
            new = new or job
        elif event["state"] == "again":
            return job
        elif event["state"] == "waiting" and event["due"] < due:
            due, waiting = event["due"], job
    if due == math.inf or (new and due > now()):
        return new
    if (delay := due - now()) > 0:
        sleep(delay)
    return waiting


def conversation(question, key, folder, send, budget, calculator, previous):
    # The runner can finish just before the driver logs the outcome.
    saved = folder / (runner._stem(key) + ".json")
    again = previous.get("state") == "again"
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
        arm=key["arm"],
        calculator=calculator,
    )[0]


def check_answers(record, allowed, key):
    for call in record["calls"]:
        name = call.get("answered_by")
        if "raw" in call and name not in allowed:
            raise ValueError(
                f"{key['model']} {key['home']} {key['arm']} answered by {name!r}"
            )


def run(
    schedule,
    homes,
    model,
    out,
    limit,
    probe,
    calculator,
    stop_after=None,
    send=runner._send,
    now=time.time,
    sleep=time.sleep,
):
    data = schedule.read_bytes()
    study = json.loads(data)
    pool = questions(homes)
    rows = study["homes"]
    if model not in study["models"] or ".." in Path(model).parts or model[:1] == "/":
        raise ValueError("Model does not match the schedule")
    allowed = study["answers"][model]
    if stop_after is not None and stop_after < 0:
        raise ValueError("The number of homes must be nonnegative")
    if {r["id"]: r["identity"] for r in rows} != {
        k: identity(q) for k, q in pool.items()
    }:
        raise ValueError("Homes do not match the schedule")
    (sample,) = questions(probe).values()
    root = out / model
    root.mkdir(parents=True, exist_ok=True)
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

    def remember(event):
        nonlocal paused, probes, probe_cost, last_probe
        state = event["state"]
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
            state == "failed" and event["reason"] in ("time", "provider")
        ):
            streak.add(job)
            if len(streak) == 3:
                paused = event["time"]
        elif state != "again":
            streak.clear()

    for event in history[1:]:
        remember(event)
    spent = sum(e["spent"] for e in latest.values())
    charged = sum(cost for _, cost, _ in spending(records))
    probe_folder = root / "probe" / str(probes + 1)
    charged += sum(cost for _, cost, _ in spending(probe_folder))
    if not math.isfinite(limit) or limit < charged + probe_cost:
        raise ValueError("Dollar limit is below spending or invalid")
    while True:
        testing = paused is not None
        if testing:
            previous = last_probe if last_probe.get("state") == "again" else {}
            due = max(paused, last_probe.get("time", 0)) + (0 if previous else 900)
            folder = root / "probe" / str(probes + 1)
            question, arm, budget = sample, "web", limit - spent - probe_cost
            sleep(max(0, min(due, paused + 86400) - now()))
            if now() >= paused + 86400:
                raise ValueError("Model paused for 24 hours")
        else:
            job = next_job(jobs, latest, now, sleep)
            if not job:
                return
            home, arm = job
            question, folder, budget = pool[home], records, limit - probe_cost
            previous = latest.get(job, {})
        key = dict(model=model, home=question[0].id, arm=arm)
        try:
            record = conversation(
                question, key, folder, send, budget, calculator, previous
            )
        except ValueError as exc:
            raise ValueError(f"{model} {key['home']} {arm}: {exc}") from exc
        check_answers(record, allowed, key)
        state, reason = outcome(record, 0 if testing else waits[job])
        stamp = now()
        event = dict(
            key,
            time=stamp,
            state=state,
            reason=reason,
            probe=testing,
            due=stamp + (3600 if state == "waiting" else 0),
            calls=len(record["calls"]),
            spent=record["spent"],
        )
        append(path, event)
        if not testing:
            spent += record["spent"] - previous.get("spent", 0)
        remember(event)


def status(schedule, out):
    study = json.loads(schedule.read_text())
    planned = len(study["homes"])
    print("model condition planned finished failed waiting dollars reserves", end=" ")
    print("per_home remaining")
    for model in study["models"]:
        root = out / model
        log = events(root / "events.jsonl")[1:]
        costs = list(spending(root / "records"))
        for folder in (root / "probe").glob("*"):
            costs.extend(spending(folder))
        for arm in ARMS:
            latest = {e["home"]: e for e in log if not e["probe"] and e["arm"] == arm}
            states = Counter(e["state"] for e in latest.values())
            failures = Counter(e["reason"] for e in latest.values() if e["reason"])
            spent = sum(c for a, c, _ in costs if a == arm)
            held = sum(c for a, c, reserve in costs if a == arm and reserve)
            ended = states["done"] + states["failed"]
            rate = spent / ended if ended else None
            print(
                model,
                arm,
                planned,
                states["done"],
                json.dumps(failures),
                states["waiting"] + states["again"],
                spent,
                held,
                rate,
                rate * (planned - ended) if ended else None,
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
