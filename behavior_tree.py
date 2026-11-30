"""Small reactive behavior-tree nodes for script-driven game AI.

Scripts build a tree from conditions and actions, then call ``tree.update(dt)``
once per frame. Sequence runs children in order; Selector tries children until
one succeeds or is still running. Children are checked again each frame.
"""


SUCCESS = "success"
FAILURE = "failure"
RUNNING = "running"


class _Node:
    def tick(self, dt):
        raise NotImplementedError

    def reset(self):
        pass


class _Condition(_Node):
    def __init__(self, check):
        self.check = check

    def tick(self, dt):
        return SUCCESS if self.check(dt) else FAILURE


class _Action(_Node):
    def __init__(self, run):
        self.run = run

    def tick(self, dt):
        result = self.run(dt)
        if result in (SUCCESS, FAILURE, RUNNING):
            return result
        return SUCCESS if result else FAILURE


class _Branch(_Node):
    def __init__(self, children):
        self.children = list(children)


class _Sequence(_Branch):
    def tick(self, dt):
        for child in self.children:
            result = child.tick(dt)
            if result == RUNNING:
                return RUNNING
            if result == FAILURE:
                return FAILURE
        return SUCCESS


class _Selector(_Branch):
    def tick(self, dt):
        for child in self.children:
            result = child.tick(dt)
            if result == RUNNING:
                return RUNNING
            if result == SUCCESS:
                return SUCCESS
        return FAILURE


class BehaviorTree:
    """Factory and runner exposed to every object and world script.

    Callbacks receive ``dt``. Conditions return True/False. Actions return
    ``BehaviorTree.RUNNING`` to keep working, ``SUCCESS`` when complete, or
    ``FAILURE`` when the action cannot be performed. Booleans are accepted too.
    """

    SUCCESS = SUCCESS
    FAILURE = FAILURE
    RUNNING = RUNNING

    def __init__(self, root):
        if not isinstance(root, _Node):
            raise TypeError("BehaviorTree needs a node made by sequence/selector/condition/action")
        self.root = root
        self.status = FAILURE

    @staticmethod
    def condition(check):
        return _Condition(check)

    @staticmethod
    def action(run):
        return _Action(run)

    @staticmethod
    def sequence(*children):
        return _Sequence(children)

    @staticmethod
    def selector(*children):
        return _Selector(children)

    def update(self, dt):
        self.status = self.root.tick(max(0.0, float(dt)))
        return self.status

    def reset(self):
        self.root.reset()
        self.status = FAILURE
