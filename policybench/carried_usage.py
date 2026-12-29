"""Whose cost, tokens and latency a release carries over from the last one's board.

The saved rows of these models hold no usage, so an export can't work the figures out,
and each release copies them. The release's driver and ``publish-dashboard`` both read
the list here. A model without usage that isn't on it gets none.
"""

#: What a model's row says of its use.
USAGE = ("costUsd", "costPerHousehold", "totalTokens", "latencySeconds")
CARRIED_USAGE = {"claude-fable-5": USAGE}
