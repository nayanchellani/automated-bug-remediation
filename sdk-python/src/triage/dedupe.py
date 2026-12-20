from collections import OrderedDict


class Window:
    """Called under the sender condition lock. Only repeated events need a final batch."""

    def __init__(self, seconds, capacity):
        self.seconds = seconds
        self.capacity = capacity
        self.pending = OrderedDict()

    def add(self, event, now, enqueue):
        self.drain(now, enqueue)
        frame = next((f for f in event["frames"] if f["in_app"]), {})
        key = (event["name"], frame.get("file"), frame.get("line"), frame.get("function"),
               None if frame else event["message"])
        if key in self.pending:
            _, repeat = self.pending[key]
            repeat["count"] += 1
            if repeat["count"] == 10000:
                enqueue(repeat)
                del self.pending[key]
            return
        if len(self.pending) >= self.capacity:
            self._finish(enqueue)
        enqueue(event)
        self.pending[key] = (now + self.seconds, dict(event, count=0))

    def _finish(self, enqueue):
        _, (_, repeat) = self.pending.popitem(last=False)
        if repeat["count"]:
            enqueue(repeat)

    def drain(self, now, enqueue):
        while self.pending:
            deadline, _ = next(iter(self.pending.values()))
            if deadline > now:
                return deadline - now
            self._finish(enqueue)
