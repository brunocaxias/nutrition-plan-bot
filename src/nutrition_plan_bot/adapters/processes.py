import asyncio
import multiprocessing
from collections.abc import Callable
from multiprocessing.connection import Connection

PROCESS_POLL_SECONDS = 0.01
PROCESS_STOP_GRACE_SECONDS = 0.25


class IsolatedProcessError(RuntimeError):
    pass


async def run_in_isolated_process(
    target: Callable[..., object],
    *args: object,
    process_name: str,
) -> object:
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_process_entrypoint,
        args=(sender, target, args),
        name=process_name,
        daemon=True,
    )
    completed = False
    try:
        process.start()
        sender.close()
        while not receiver.poll():
            if not process.is_alive():
                if receiver.poll():
                    break
                raise IsolatedProcessError(f"{process_name} exited unexpectedly")
            await asyncio.sleep(PROCESS_POLL_SECONDS)
        succeeded, payload = receiver.recv()
        completed = True
        if succeeded:
            return payload
        if isinstance(payload, BaseException):
            raise payload
        raise IsolatedProcessError(f"{process_name} returned an invalid error")
    finally:
        receiver.close()
        sender.close()
        await _stop_process(process, terminate_immediately=not completed)


def _process_entrypoint(
    sender: Connection,
    target: Callable[..., object],
    args: tuple[object, ...],
) -> None:
    try:
        response = (True, target(*args))
    except BaseException as exc:
        response = (False, exc)
    try:
        sender.send(response)
    finally:
        sender.close()


async def _stop_process(process, *, terminate_immediately: bool) -> None:
    if process.pid is None:
        return
    if not terminate_immediately:
        await _wait_for_process_exit(process, PROCESS_STOP_GRACE_SECONDS)
    if process.is_alive():
        process.terminate()
        await _wait_for_process_exit(process, PROCESS_STOP_GRACE_SECONDS)
    if process.is_alive():
        process.kill()
        await _wait_for_process_exit(process, PROCESS_STOP_GRACE_SECONDS)
    process.join(timeout=0)
    process.close()


async def _wait_for_process_exit(process, timeout_seconds: float) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    while process.is_alive() and loop.time() < deadline:
        await asyncio.sleep(PROCESS_POLL_SECONDS)
