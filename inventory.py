"""Small stack-based inventory available to object and world scripts."""


class Inventory:
    """Fixed-size inventory with stack limits and JSON-friendly save data."""

    def __init__(self, capacity=20, stack_limit=99, items=None):
        self.capacity = max(0, int(capacity))
        self.stack_limit = max(1, int(stack_limit))
        self._slots = [None for _ in range(self.capacity)]
        for entry in items or []:
            if isinstance(entry, dict):
                self.add(entry.get("item", ""), entry.get("quantity", 0))

    @property
    def used_slots(self):
        return sum(slot is not None for slot in self._slots)

    @property
    def free_slots(self):
        return self.capacity - self.used_slots

    @property
    def is_full(self):
        return self.free_slots == 0

    def count(self, item):
        item = str(item)
        return sum(slot["quantity"] for slot in self._slots
                   if slot and slot["item"] == item)

    def has(self, item, quantity=1):
        return self.count(item) >= max(0, int(quantity))

    def add(self, item, quantity=1):
        """Add all of quantity, or leave the inventory unchanged if it won't fit."""
        item = str(item).strip()
        quantity = int(quantity)
        if not item or quantity <= 0:
            return False

        room = sum(self.stack_limit - slot["quantity"] for slot in self._slots
                   if slot and slot["item"] == item)
        room += self.free_slots * self.stack_limit
        if room < quantity:
            return False

        remaining = quantity
        for slot in self._slots:
            if slot and slot["item"] == item:
                added = min(remaining, self.stack_limit - slot["quantity"])
                slot["quantity"] += added
                remaining -= added
                if remaining == 0:
                    return True
        for index, slot in enumerate(self._slots):
            if slot is None:
                added = min(remaining, self.stack_limit)
                self._slots[index] = {"item": item, "quantity": added}
                remaining -= added
                if remaining == 0:
                    return True
        return True

    def remove(self, item, quantity=1):
        """Remove quantity if present. Returns False without changes if short."""
        item = str(item)
        quantity = int(quantity)
        if quantity <= 0 or self.count(item) < quantity:
            return False
        remaining = quantity
        for index, slot in enumerate(self._slots):
            if not slot or slot["item"] != item:
                continue
            taken = min(remaining, slot["quantity"])
            slot["quantity"] -= taken
            remaining -= taken
            if slot["quantity"] == 0:
                self._slots[index] = None
            if remaining == 0:
                return True
        return True

    def get_items(self):
        """Return occupied slots as a fresh list of {item, quantity} dictionaries."""
        return [dict(slot) for slot in self._slots if slot is not None]

    def clear(self):
        self._slots = [None for _ in range(self.capacity)]

    def to_dict(self):
        return {
            "capacity": self.capacity,
            "stack_limit": self.stack_limit,
            "items": self.get_items(),
        }

    @classmethod
    def from_dict(cls, data):
        data = data if isinstance(data, dict) else {}
        return cls(data.get("capacity", 20), data.get("stack_limit", 99),
                   data.get("items", []))
