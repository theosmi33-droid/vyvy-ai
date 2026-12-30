#!/usr/bin/env python3
"""Reicht Verbindungen Byte für Byte an genau ein festes Ziel weiter. Er liest nichts mit, ändert nichts und schreibt kein Protokoll.

    weiterleiter.py 0.0.0.0:8000 dienst:8000

Warum es ihn gibt: ein Container, der nur in einem internen Netz von Docker liegt, kann keinen Port veröffentlichen. In compose.yaml steht deshalb dieser Container mit dem veröffentlichten Port vor dem Dienst,
und nur er hängt zusätzlich an einem Netz nach außen. Am Einzelplatz nutzt ihn auch der Einstieg (entry.py), damit der Dienst selbst auf 127.0.0.1 bleibt."""

from __future__ import annotations

import asyncio
import contextlib
import queue
import signal
import sys
import threading

BLOCK = 64 * 1024
HOECHSTENS = 64  # gleichzeitige Verbindungen; weitere warten, bis eine endet (der Dienst schließt untätige nach 30 s)


async def _pumpe(quelle: asyncio.StreamReader, senke: asyncio.StreamWriter) -> None:
    while block := await quelle.read(BLOCK):
        senke.write(block)
        await senke.drain()
    senke.write_eof()


async def _verbindung(ziel: tuple[str, int], leser: asyncio.StreamReader, schreiber: asyncio.StreamWriter) -> None:
    """Endet, sobald das Ziel fertig ist oder eine Seite abbricht; dann schließen beide."""
    offen = [schreiber]
    hin = None
    try:
        z_leser, z_schreiber = await asyncio.wait_for(asyncio.open_connection(*ziel), 10)
        offen.append(z_schreiber)
        hin = asyncio.create_task(_pumpe(leser, z_schreiber))
        await _pumpe(z_leser, schreiber)
    except OSError:
        pass
    finally:
        if hin:
            hin.cancel()
            await asyncio.gather(hin, return_exceptions=True)
        for s in offen:
            s.close()
            with contextlib.suppress(OSError):
                await s.wait_closed()


async def weiterleiten(hoeren: tuple[str, int], ziel: tuple[str, int], bereit=lambda port: None) -> None:
    asyncio.get_running_loop().set_exception_handler(lambda *_: None)
    grenze = asyncio.Semaphore(HOECHSTENS)

    laufend: set[asyncio.Task] = set()  # asyncio hält Aufgaben nur schwach: ohne diese Liste räumt Python eine Verbindung weg, deren Gegenstelle fertig gesendet hat, und die Antwort bleibt leer

    async def neu(leser, schreiber):
        aufgabe = asyncio.current_task()
        laufend.add(aufgabe)
        aufgabe.add_done_callback(laufend.discard)
        async with grenze:
            await _verbindung(ziel, leser, schreiber)

    async with await asyncio.start_server(neu, *hoeren) as server:
        bereit(server.sockets[0].getsockname()[1])
        await server.serve_forever()


def im_hintergrund(hoeren: tuple[str, int], ziel: tuple[str, int]) -> int:
    """Läuft in einem eigenen Faden bis zum Ende des Programms; Rückgabe: der Port. OSError, wenn die Adresse nicht frei ist."""
    antwort: queue.Queue = queue.Queue()

    def laufe():
        try:
            asyncio.run(weiterleiten(hoeren, ziel, antwort.put))
        except OSError as e:
            antwort.put(e)

    threading.Thread(target=laufe, daemon=True).start()
    if isinstance(ergebnis := antwort.get(timeout=30), OSError):
        raise ergebnis
    return ergebnis


async def _als_programm(hoeren: tuple[str, int], ziel: tuple[str, int]) -> None:
    aufgabe = asyncio.create_task(weiterleiten(hoeren, ziel))
    schleife = asyncio.get_running_loop()
    if sys.platform == "win32":  # dort gibt es add_signal_handler nicht; von außen kommt Strg+Untbr
        for sig in (signal.SIGBREAK, signal.SIGINT):
            signal.signal(sig, lambda *_: schleife.call_soon_threadsafe(aufgabe.cancel))
    else:
        for sig in (signal.SIGTERM, signal.SIGINT):
            schleife.add_signal_handler(sig, aufgabe.cancel)
    with contextlib.suppress(asyncio.CancelledError):
        await aufgabe


def _adresse(text: str) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    return host, int(port)


if __name__ == "__main__":
    asyncio.run(_als_programm(_adresse(sys.argv[1]), _adresse(sys.argv[2])))
