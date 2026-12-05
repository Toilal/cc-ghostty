"""Method calls on the D-Bus session bus over one kept connection, standard library
only: a process asking every second (the watcher) would otherwise start a `gdbus`
each time.

Only what cc-ghostty asks: calls with no argument or one string, whose reply is a
single unsigned integer (`u`, `t`).
"""

from __future__ import annotations

import os
import socket
import struct

TIMEOUT = 2.0
_METHOD_CALL, _METHOD_RETURN, _ERROR = 1, 2, 3
_PATH, _INTERFACE, _MEMBER, _REPLY_SERIAL, _DESTINATION, _SIGNATURE = 1, 2, 3, 5, 6, 8


class Error(Exception):
    """No session bus, or a call it refused or did not answer."""


class Refused(Error):
    """The call reached its destination, which answered with an error."""


def _pad(data: bytearray, alignment: int) -> None:
    data.extend(b"\0" * (-len(data) % alignment))


def _string(data: bytearray, text: str) -> None:
    raw = text.encode()
    _pad(data, 4)
    data.extend(struct.pack("<I", len(raw)) + raw + b"\0")


def _field(data: bytearray, code: int, signature: str, value: str) -> None:
    _pad(data, 8)
    data.extend(bytes([code, 1]) + signature.encode() + b"\0")
    if signature == "g":
        data.extend(bytes([len(value)]) + value.encode() + b"\0")
    else:
        _string(data, value)


def _call_message(
    serial: int, destination: str, path: str, interface: str, member: str, arg: str
) -> bytes:
    body = bytearray()
    if arg:
        _string(body, arg)
    fields = bytearray()
    _field(fields, _PATH, "o", path)
    _field(fields, _INTERFACE, "s", interface)
    _field(fields, _MEMBER, "s", member)
    _field(fields, _DESTINATION, "s", destination)
    if arg:
        _field(fields, _SIGNATURE, "g", "s")
    message = bytearray(b"l" + bytes([_METHOD_CALL, 0, 1]))
    message.extend(struct.pack("<III", len(body), serial, len(fields)) + fields)
    _pad(message, 8)
    return bytes(message + body)


def _socket_path(address: str) -> str:
    for entry in address.split(";"):
        transport, _, options = entry.partition(":")
        if transport != "unix":
            continue
        values = dict(o.split("=", 1) for o in options.split(",") if "=" in o)
        if "path" in values:
            return values["path"]
        if "abstract" in values:
            return "\0" + values["abstract"]
    raise Error(f"no unix address in {address!r}")


class Connection:
    def __init__(self, address: str) -> None:
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(TIMEOUT)
        self._buffer = b""
        self._serial = 0
        try:
            self._sock.connect(_socket_path(address))
            self._sock.sendall(
                b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n"
            )
            if not self._line().startswith(b"OK "):
                raise Error("the session bus refused the authentication")
            self._sock.sendall(b"BEGIN\r\n")
            self._ask("org.freedesktop.DBus", "/org/freedesktop/DBus",
                      "org.freedesktop.DBus", "Hello", "")  # fmt: skip
        except OSError as error:
            self.close()
            raise Error(str(error)) from error
        except Error:
            self.close()
            raise

    def close(self) -> None:
        self._sock.close()

    def _read(self, size: int) -> bytes:
        while len(self._buffer) < size:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise Error("the session bus closed the connection")
            self._buffer += chunk
        data, self._buffer = self._buffer[:size], self._buffer[size:]
        return data

    def _line(self) -> bytes:
        while b"\r\n" not in self._buffer:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise Error("the session bus closed the connection")
            self._buffer += chunk
        line, _, self._buffer = self._buffer.partition(b"\r\n")
        return line

    def _message(self) -> tuple[int, dict[int, object], bytes, str]:
        """The next message: its type, header fields, body and byte order."""
        fixed = self._read(16)
        order = "<" if fixed[:1] == b"l" else ">"
        body_length, _, fields_length = struct.unpack(order + "III", fixed[4:16])
        fields_data = self._read(fields_length + (-(16 + fields_length) % 8))
        body = self._read(body_length)
        fields: dict[int, object] = {}
        at = 0
        while at < fields_length:
            at += -at % 8
            code, size = fields_data[at], fields_data[at + 1]
            signature = fields_data[at + 2 : at + 2 + size].decode()
            at += 3 + size
            if signature == "u":
                at += -(at + 16) % 4
                fields[code] = struct.unpack(order + "I", fields_data[at : at + 4])[0]
                at += 4
            elif signature == "g":
                length = fields_data[at]
                fields[code] = fields_data[at + 1 : at + 1 + length].decode()
                at += length + 2
            else:
                at += -(at + 16) % 4
                (length,) = struct.unpack(order + "I", fields_data[at : at + 4])
                fields[code] = fields_data[at + 4 : at + 4 + length].decode()
                at += length + 5
        return fixed[1], fields, body, order

    def _ask(
        self, destination: str, path: str, interface: str, member: str, arg: str
    ) -> tuple[str, bytes, str]:
        self._serial += 1
        serial = self._serial
        message = _call_message(serial, destination, path, interface, member, arg)
        try:
            self._sock.sendall(message)
            while True:
                kind, fields, body, order = self._message()
                if kind not in (_METHOD_RETURN, _ERROR):
                    continue
                if fields.get(_REPLY_SERIAL) != serial:
                    continue
                if kind == _ERROR:
                    raise Refused(f"{member}: {fields.get(4, 'error')}")
                return str(fields.get(_SIGNATURE, "")), body, order
        except OSError as error:
            raise Error(str(error)) from error

    def call_uint(
        self, destination: str, path: str, interface: str, member: str, arg: str = ""
    ) -> int:
        """A method's reply, a single `u` or `t`."""
        signature, body, order = self._ask(destination, path, interface, member, arg)
        if signature == "u":
            return int(struct.unpack(order + "I", body[:4])[0])
        if signature == "t":
            return int(struct.unpack(order + "Q", body[:8])[0])
        raise Refused(f"{member}: unexpected reply {signature!r}")


_connection: Connection | None = None


def call_uint(
    destination: str, path: str, interface: str, member: str, arg: str = ""
) -> int:
    """A call on the session bus, over the connection this process keeps (opened
    again once after a failure)."""
    global _connection
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not address:
        raise Error("no session bus")
    for attempt in (1, 2):
        if _connection is None:
            _connection = Connection(address)
        try:
            return _connection.call_uint(destination, path, interface, member, arg)
        except Refused:
            raise
        except Error:
            _connection.close()
            _connection = None
            if attempt == 2:
                raise
    raise Error("unreachable")
