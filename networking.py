"""
networking.py — Multiplayer networking (Host/Client, object sync, RPCs,
network variables, LAN auto-discovery).

ARCHITECTURE — authoritative HOST:
  One machine calls network.host(port) and becomes the HOST (local_id 0).
  Every other machine calls network.connect(ip, port) — or skips typing
  an IP entirely with network.discover_hosts() / network.auto_connect(),
  see DISCOVERY below — and becomes a CLIENT. The host is the single
  source of truth for:
    - the transform (x, y, rotation) of every object with a Networked
      component (see components.py) — the host broadcasts these
      periodically, clients receive and smoothly interpolate toward
      them instead of re-simulating locally (independent simulation on
      every machine would drift out of sync with everyone else's).
    - networked variables — prop("hp", 100, networked=True) — writes
      anywhere get broadcast to every connected machine automatically.

  This is deliberately simpler than a full peer-to-peer / distributed-
  authority system (no ownership hand-off, no client-side prediction) —
  same mental model as a typical "server-authoritative" multiplayer
  game. Good enough for co-op/small-scale multiplayer; if you outgrow
  it, the message protocol below is a reasonable place to extend from.

WIRE FORMAT: newline-delimited JSON over TCP. Simple, debuggable, and
plays nicely with LAN/firewalls. Swap for UDP + a binary format later
if you need to scale beyond a handful of players.

DISCOVERY (LAN only): alongside the TCP game connection, a hosting
machine also runs a small UDP broadcast responder. A client can send a
UDP broadcast ping and collect replies from any host currently
listening, instead of needing to know its IP address ahead of time.
This only reaches machines on the SAME local network/subnet — it does
not work across the internet or most routers, same limitation as any
LAN "Find Game" list.

    def on_start():
        hosts = network.discover_hosts(timeout=1.5)   # blocks briefly
        if hosts:
            h = hosts[0]
            network.connect(h["ip"], h["port"])
        else:
            print("No hosts found on LAN")

    # Or the one-liner — discover + connect to the first host found:
    def on_start():
        if not network.auto_connect():
            print("No hosts found — hosting instead")
            network.host()

Exposed to scripts as the `network` global (see scripting.py) — no
import needed:

    def on_start():
        network.host(7777)                        # OR:
        network.connect("192.168.1.20", 7777)      # OR:
        network.auto_connect()                     # discover + connect

    def on_network_client_joined(client_id):
        print(f"Player {client_id} joined!")

    def on_network_client_left(client_id):
        print(f"Player {client_id} left")

    def on_network_disconnected():
        print("Lost connection to host")

    # RPCs — calls on_<event_name>(*args) on every connected machine
    # (or just the host, for a "request" the host decides on):
    network.rpc("player_scored", "Alice", 10, target="all")
    def on_player_scored(name, amount):
        game.increment("score", amount)

    # Networked variables — declare with networked=True, then just set
    # it like any other prop; the change is broadcast automatically:
    hp = prop("hp", 100, "int", "Health", networked=True)
    def on_update(dt):
        self.props["hp"] -= 1

    # Host-only: spawn/despawn an object and replicate it (same name)
    # to every client, so Networked-component sync lines up:
    network.spawn("EnemyTemplate", x=200, y=100)
    network.despawn(enemy_name)
"""

import socket
import threading
import queue
import json
import time


DEFAULT_PORT = 7777
TRANSFORM_HZ = 20.0   # how often the host broadcasts object transforms
DISCOVERY_PORT_OFFSET = 1   # UDP discovery listens on TCP port + 1
DISCOVERY_MAGIC = "PYGSTUDIO_DISCOVER"


def _encode(msg):
    return (json.dumps(msg) + "\n").encode("utf-8")


class _SocketReader(threading.Thread):
    """Background thread: blocks on recv(), decodes newline-delimited
    JSON, and pushes each message (tagged with who sent it) onto a
    thread-safe queue for the main thread to drain in
    NetworkManager.update() — keeps all game-state mutation on the main
    thread, where the rest of the engine expects it to happen."""

    def __init__(self, sock, out_queue, sender_id, on_disconnect):
        super().__init__(daemon=True)
        self.sock = sock
        self.out_queue = out_queue
        self.sender_id = sender_id
        self.on_disconnect = on_disconnect
        self._buf = b""
        self._stopped = False

    def run(self):
        try:
            while not self._stopped:
                chunk = self.sock.recv(65536)
                if not chunk:
                    break
                self._buf += chunk
                while b"\n" in self._buf:
                    line, self._buf = self._buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                        msg["_from"] = self.sender_id
                        self.out_queue.put(msg)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            if not self._stopped:
                self._stopped = True
                self.on_disconnect()

    def stop(self):
        self._stopped = True
        try:
            self.sock.close()
        except Exception:
            pass


class NetworkManager:
    """Injected as the global `network` object into every script — see
    the module docstring above for usage examples."""

    def __init__(self, log_fn=None):
        self._log = log_fn or (lambda msg, level="info": None)
        self.role = "offline"          # "offline" | "host" | "client"
        self.local_id = 0              # 0 always means "the host"

        self._server_sock = None
        self._accept_thread = None
        self._clients = {}             # client_id -> socket   (host only; client has {0: host_sock})
        self._readers = {}             # client_id -> _SocketReader
        self._clients_lock = threading.Lock()
        self._next_client_id = 1

        self._inbox = queue.Queue()
        self._disconnects = queue.Queue()
        self._joins = queue.Queue()

        self._tick_accum = 0.0

        # LAN discovery (host side) — see _start_discovery_responder /
        # discover_hosts / auto_connect below.
        self._discovery_sock = None
        self._discovery_thread = None
        self._host_name = "Untitled Game"

        # Bound once Play starts (see bind()) — lets NetworkManager
        # apply incoming state and fire RPCs without importing
        # World/ScriptRunner itself.
        self._world = None
        self._scripts = None

    # ── Binding (called once by the engine when Play starts) ───────────────

    def bind(self, world, script_runner):
        self._world = world
        self._scripts = script_runner

    # ── Status ───────────────────────────────────────────────────────────

    @property
    def is_host(self):
        return self.role == "host"

    @property
    def is_client(self):
        return self.role == "client"

    @property
    def is_connected(self):
        return self.role in ("host", "client")

    @property
    def client_count(self):
        """Host only — how many clients are currently connected."""
        with self._clients_lock:
            return len(self._clients)

    def client_ids(self):
        """Host only — the client ids currently connected."""
        with self._clients_lock:
            return list(self._clients.keys())

    # ── Connection lifecycle ─────────────────────────────────────────────

    def host(self, port=DEFAULT_PORT):
        """Start listening for client connections. This machine becomes
        the authoritative host (local_id 0). Returns True on success."""
        if self.is_connected:
            self._log("[network] already hosting/connected — disconnect first", "warn")
            return False
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("0.0.0.0", int(port)))
            srv.listen(8)
        except Exception as e:
            self._log(f"[network] couldn't host on port {port}: {e}", "error")
            return False
        self._server_sock = srv
        self.role = "host"
        self.local_id = 0
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()
        self._start_discovery_responder(int(port))
        self._log(f"[network] hosting on port {port}", "info")
        return True

    def connect(self, host_ip, port=DEFAULT_PORT, timeout=5.0):
        """Connect to a host. Briefly blocks while the TCP handshake
        completes — fine to call from a script's on_start. Returns True
        if the connection was established (the assigned local_id
        arrives a moment later via the "hello" message)."""
        if self.is_connected:
            self._log("[network] already hosting/connected — disconnect first", "warn")
            return False
        try:
            sock = socket.create_connection((host_ip, int(port)), timeout=timeout)
        except Exception as e:
            self._log(f"[network] couldn't connect to {host_ip}:{port}: {e}", "error")
            return False
        self.role = "client"
        reader = _SocketReader(sock, self._inbox, 0, self._on_host_disconnected)
        with self._clients_lock:
            self._clients[0] = sock
            self._readers[0] = reader
        reader.start()
        self._log(f"[network] connected to {host_ip}:{port}", "info")
        return True

    # ── LAN discovery ────────────────────────────────────────────────────

    def _start_discovery_responder(self, game_port):
        """Host-side: reply to UDP broadcast pings with our connection
        info, so discover_hosts() can find us on the LAN. Runs its own
        tiny background thread; failing to bind (e.g. port already in
        use by something else) is logged but never fatal to hosting
        itself — the TCP game connection still works fine, players just
        can't auto-discover it and need connect(ip, port) instead."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", game_port + DISCOVERY_PORT_OFFSET))
            sock.settimeout(0.5)
        except Exception as e:
            self._log(f"[network] discovery responder failed to bind: {e}", "warn")
            return
        self._discovery_sock = sock

        def _respond_loop():
            while self.role == "host" and self._discovery_sock:
                try:
                    data, addr = sock.recvfrom(1024)
                    msg = json.loads(data.decode("utf-8"))
                    if msg.get("magic") == DISCOVERY_MAGIC and msg.get("type") == "ping":
                        reply = json.dumps({
                            "magic": DISCOVERY_MAGIC, "type": "pong",
                            "name": self._host_name, "port": game_port,
                            "players": self.client_count,
                        }).encode("utf-8")
                        sock.sendto(reply, addr)
                except socket.timeout:
                    continue
                except Exception:
                    break

        self._discovery_thread = threading.Thread(target=_respond_loop, daemon=True)
        self._discovery_thread.start()

    def discover_hosts(self, port=DEFAULT_PORT, timeout=1.5):
        """Broadcast a UDP ping on the local network and collect replies
        from any hosts currently listening. LAN-only (broadcasts don't
        cross routers). BLOCKS the calling thread for up to `timeout`
        seconds — fine for a one-shot call (e.g. a "Find Game" button),
        but calling it from on_start() will freeze that frame briefly.

        Returns a list of dicts: {"ip", "port", "name", "players"},
        deduplicated by (ip, port). Empty list if nothing responds.

        Usage:
            def on_start():
                hosts = network.discover_hosts(timeout=1.5)
                if hosts:
                    h = hosts[0]
                    network.connect(h["ip"], h["port"])
                else:
                    print("No hosts found on LAN")
        """
        found = {}
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.2)
            ping = json.dumps({"magic": DISCOVERY_MAGIC, "type": "ping"}).encode("utf-8")
            sock.sendto(ping, ("<broadcast>", port + DISCOVERY_PORT_OFFSET))

            end = time.time() + timeout
            while time.time() < end:
                try:
                    data, addr = sock.recvfrom(1024)
                    msg = json.loads(data.decode("utf-8"))
                    if msg.get("magic") == DISCOVERY_MAGIC and msg.get("type") == "pong":
                        key = (addr[0], msg.get("port", port))
                        found[key] = {"ip": addr[0], "port": msg.get("port", port),
                                     "name": msg.get("name", "Game"),
                                     "players": msg.get("players", 0)}
                except socket.timeout:
                    continue
                except Exception:
                    continue
            sock.close()
        except Exception as e:
            self._log(f"[network] discovery failed: {e}", "warn")
        return list(found.values())

    def auto_connect(self, port=DEFAULT_PORT, timeout=1.5):
        """Convenience — discover_hosts() then connect to the first one
        found. Returns True if a connection was made."""
        hosts = self.discover_hosts(port=port, timeout=timeout)
        if not hosts:
            return False
        h = hosts[0]
        return self.connect(h["ip"], h["port"])

    def disconnect(self):
        if self._discovery_sock:
            try: self._discovery_sock.close()
            except Exception: pass
            self._discovery_sock = None
        if self.role == "host":
            with self._clients_lock:
                items = list(self._clients.items())
                readers = list(self._readers.values())
                self._clients = {}
                self._readers = {}
            for cid, sock in items:
                self._send_to_socket(sock, {"type": "disconnect"})
                try: sock.close()
                except Exception: pass
            for reader in readers:
                reader.stop()
            if self._server_sock:
                try: self._server_sock.close()
                except Exception: pass
        elif self.role == "client":
            with self._clients_lock:
                sock = self._clients.pop(0, None)
                reader = self._readers.pop(0, None)
            if sock:
                try: sock.close()
                except Exception: pass
            if reader:
                reader.stop()
        self.role = "offline"
        self.local_id = 0
        self._server_sock = None
        self._accept_thread = None
        self._tick_accum = 0.0
        self._log("[network] disconnected", "info")

    def reset(self):
        """Called by the engine when Play stops."""
        if self.is_connected:
            self.disconnect()
        self._world = None
        self._scripts = None

    def _on_host_disconnected(self):
        self._disconnects.put(0)

    def _on_client_disconnected(self, cid):
        self._disconnects.put(cid)

    def _accept_loop(self):
        while self.role == "host" and self._server_sock:
            try:
                conn, addr = self._server_sock.accept()
            except Exception:
                break
            cid = self._next_client_id
            self._next_client_id += 1
            reader = _SocketReader(conn, self._inbox, cid,
                                   lambda c=cid: self._on_client_disconnected(c))
            with self._clients_lock:
                self._clients[cid] = conn
                self._readers[cid] = reader
            reader.start()
            self._send_to_socket(conn, {"type": "hello", "client_id": cid})
            self._joins.put(cid)

    # ── Sending ──────────────────────────────────────────────────────────

    def _send_to_socket(self, sock, msg):
        try:
            sock.sendall(_encode(msg))
            return True
        except Exception:
            return False

    def send_to(self, client_id, msg):
        """Host only — send a message to one specific client."""
        with self._clients_lock:
            sock = self._clients.get(client_id)
        if sock:
            self._send_to_socket(sock, msg)

    def broadcast(self, msg, exclude=None):
        """Host: send to every connected client (optionally skipping
        one, e.g. the one that sent it). Client: send to the host (its
        only peer)."""
        with self._clients_lock:
            items = list(self._clients.items())
        for cid, sock in items:
            if cid == exclude:
                continue
            self._send_to_socket(sock, msg)

    # ── Per-frame pump ───────────────────────────────────────────────────

    def update(self, dt):
        """Call once per frame while Play is running. Drains incoming
        messages, fires the on_network_* script hooks, and — on the
        host — periodically broadcasts Networked-component transforms."""
        if not self.is_connected:
            return

        while True:
            try:
                cid = self._joins.get_nowait()
            except queue.Empty:
                break
            self._handle_client_joined(cid)

        while True:
            try:
                msg = self._inbox.get_nowait()
            except queue.Empty:
                break
            sender = msg.pop("_from", 0)
            self._handle_message(sender, msg)

        while True:
            try:
                cid = self._disconnects.get_nowait()
            except queue.Empty:
                break
            if self.role == "host":
                with self._clients_lock:
                    self._clients.pop(cid, None)
                    self._readers.pop(cid, None)
                if self._scripts:
                    self._scripts.call_fn("on_network_client_left", cid)
            else:
                self.disconnect()
                if self._scripts:
                    self._scripts.call_fn("on_network_disconnected")

        if self.role == "host" and self._world is not None:
            self._tick_accum += dt
            interval = 1.0 / TRANSFORM_HZ
            if self._tick_accum >= interval:
                self._tick_accum -= interval
                self._broadcast_transforms()

    # ── Message handling ─────────────────────────────────────────────────

    def _handle_message(self, sender, msg):
        mtype = msg.get("type")
        if mtype == "hello":
            self.local_id = msg.get("client_id", self.local_id)
            self._log(f"[network] assigned client id {self.local_id}", "info")
        elif mtype == "disconnect":
            self.disconnect()
            if self._scripts:
                self._scripts.call_fn("on_network_disconnected")
        elif mtype == "rpc":
            self._handle_rpc(sender, msg)
        elif mtype == "transform":
            self._apply_transform(msg)
        elif mtype == "propset":
            self._apply_propset(msg)
        elif mtype == "spawn":
            self._apply_spawn(msg)
        elif mtype == "despawn":
            self._apply_despawn(msg)

    def _handle_client_joined(self, cid):
        # Bring the new client up to date on dynamic state — the STATIC
        # scene is already identical on both ends (same saved project),
        # so we only need to send current transforms/networked-prop
        # values for objects that exist right now.
        if self._world is not None:
            for obj in self._world.objects:
                comp = self._networked_comp(obj)
                if comp and comp.enabled:
                    self.send_to(cid, {"type": "transform", "obj": obj.name,
                                       "x": obj.x, "y": obj.y, "rotation": obj.rotation})
                for key, meta in (getattr(obj, "props", None) or {}).items():
                    if meta.get("networked"):
                        self.send_to(cid, {"type": "propset", "obj": obj.name,
                                           "key": key, "value": meta.get("value")})
        if self._scripts:
            self._scripts.call_fn("on_network_client_joined", cid)

    def _handle_rpc(self, sender, msg):
        event = msg.get("event")
        args = msg.get("args", [])
        target = msg.get("target", "all")
        if target == "host":
            if self.is_host:
                self._fire_local(event, args)
            return
        # target == "all"
        self._fire_local(event, args)
        if self.is_host:
            self.broadcast(msg, exclude=sender)

    def _apply_transform(self, msg):
        if self._world is None:
            return
        obj = self._find(msg.get("obj"))
        if obj is None:
            return
        comp = self._networked_comp(obj)
        if comp:
            comp.receive_transform(msg.get("x", obj.x), msg.get("y", obj.y),
                                   msg.get("rotation", obj.rotation))
        else:
            obj.x = msg.get("x", obj.x)
            obj.y = msg.get("y", obj.y)
            obj.rotation = msg.get("rotation", obj.rotation)

    def _apply_propset(self, msg):
        obj = self._find(msg.get("obj"))
        if obj is None or not hasattr(obj, "props"):
            return
        key = msg.get("key")
        if key in obj.props:
            obj.props[key]["value"] = msg.get("value")

    def _apply_spawn(self, msg):
        self._do_spawn(msg.get("template"), msg.get("x"), msg.get("y"),
                       forced_name=msg.get("name"), overrides=msg.get("overrides") or {})

    def _apply_despawn(self, msg):
        if self._world is None:
            return
        obj = self._find(msg.get("name"))
        if obj is not None:
            self._world.objects.remove(obj)
            if self._scripts:
                self._scripts.stop_for_object(obj)

    # ── Helpers ──────────────────────────────────────────────────────────

    def _find(self, name):
        if self._world is None or not name:
            return None
        return next((o for o in self._world.objects if o.name == name), None)

    def _networked_comp(self, obj):
        for c in getattr(obj, "components", []):
            if c.comp_type == "Networked":
                return c
        return None

    def _broadcast_transforms(self):
        for obj in self._world.objects:
            comp = self._networked_comp(obj)
            if comp and comp.enabled and comp.sync_transform:
                self.broadcast({"type": "transform", "obj": obj.name,
                               "x": obj.x, "y": obj.y, "rotation": obj.rotation})

    def _fire_local(self, event_name, args):
        if self._scripts:
            self._scripts.call_fn(f"on_{event_name}", *args)

    def _do_spawn(self, template_name, x=None, y=None, forced_name=None, overrides=None):
        if self._world is None:
            return None
        template = self._find(template_name)
        if template is None:
            self._log(f"[network] no object named '{template_name}' to spawn", "error")
            return None
        copy = template.copy()
        copy.name = forced_name or self._world._unique_name(template.name)
        if x is not None: copy.x = float(x)
        if y is not None: copy.y = float(y)
        copy.visible = True
        for k, v in (overrides or {}).items():
            if hasattr(copy, k):
                setattr(copy, k, v)
        self._world.objects.append(copy)
        if self._scripts:
            self._scripts.start_for_object(copy)
        return copy

    # ── Script-facing API ────────────────────────────────────────────────

    def rpc(self, event_name, *args, target="all"):
        """Fire a networked RPC. target="all" (default) calls
        on_<event_name>(*args) on every connected machine, including
        this one, immediately (no round-trip needed to see your own
        call). target="host" only runs it on the host — use this for
        anything a client shouldn't get to decide the outcome of
        itself, e.g. "I'd like to pick up this item"."""
        if not self.is_connected:
            self._log("[network] rpc() called while not connected — ignored", "warn")
            return
        msg = {"type": "rpc", "event": event_name, "args": list(args), "target": target}
        if target == "host":
            if self.is_host:
                self._fire_local(event_name, args)
            else:
                self.broadcast(msg)
            return
        self._fire_local(event_name, args)
        self.broadcast(msg)

    def sync_prop(self, obj_name, key, value):
        """Broadcast a networked prop() value change. Called
        automatically when a script writes self.props[key] for a prop
        declared with prop(..., networked=True) — see PropsProxy in
        scripting.py. You normally never need to call this directly."""
        if not self.is_connected:
            return
        self.broadcast({"type": "propset", "obj": obj_name, "key": key, "value": value})

    def spawn(self, template_name, x=None, y=None, **overrides):
        """HOST ONLY — spawn an object and replicate it (with the exact
        same name) to every connected client, so any Networked
        component on it stays in sync (transform sync matches objects
        by name). For a purely cosmetic object nobody else needs to
        see, just use the regular spawn() global instead."""
        if not self.is_host:
            self._log("[network] network.spawn() only works on the host", "warn")
            return None
        raw = self._do_spawn(template_name, x, y, overrides=overrides)
        if raw is None:
            return None
        self.broadcast({"type": "spawn", "template": template_name, "name": raw.name,
                       "x": raw.x, "y": raw.y, "overrides": overrides})
        from scripting import ObjectProxy
        return ObjectProxy(raw)

    def despawn(self, obj_name_or_proxy):
        """HOST ONLY — remove an object locally and tell every client
        to remove their copy too (matched by name)."""
        if not self.is_host:
            self._log("[network] network.despawn() only works on the host", "warn")
            return
        from scripting import ObjectProxy
        if isinstance(obj_name_or_proxy, ObjectProxy):
            name = object.__getattribute__(obj_name_or_proxy, "_obj").name
        else:
            name = str(obj_name_or_proxy)
        obj = self._find(name)
        if obj is not None and self._world is not None:
            self._world.objects.remove(obj)
            if self._scripts:
                self._scripts.stop_for_object(obj)
        self.broadcast({"type": "despawn", "name": name})

    def __repr__(self):
        return f"<NetworkManager role={self.role} local_id={self.local_id}>"
