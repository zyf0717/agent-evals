"""Expose the run's host Halogen socket on the trial's loopback interface."""

import asyncio


async def copy(source, target):
    while block := await source.read(65536):
        target.write(block)
        await target.drain()
    target.write_eof()


async def relay(reader, writer):
    upstream = None
    try:
        response, upstream = await asyncio.open_unix_connection("/run/halogen.sock")
        await asyncio.gather(copy(reader, upstream), copy(response, writer))
    except OSError:
        pass
    finally:
        writer.close()
        if upstream is not None:
            upstream.close()


async def main():
    async with await asyncio.start_server(relay, "127.0.0.1", 1234) as server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
