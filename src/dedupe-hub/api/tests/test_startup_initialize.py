"""
Startup replays the last message on the topic before the API is ready
(OSDEV-3373).

`initialize()` used to treat a topic as empty only when its log end offset
was 0. Once every record on a used topic has aged out of retention, the log
start offset catches up with the log end offset instead, so startup sought to
an offset that no longer existed and waited on `getone()` forever. These tests
drive `initialize()` against a mocked consumer.
"""
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiokafka import TopicPartition

from app import main
from app.config import settings

TP = TopicPartition(settings.topic_dedupe_basic_name, 0)


class InitializeTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.consumer = MagicMock()
        self.consumer.start = AsyncMock()
        self.consumer.assignment.return_value = {TP}
        self.consumer.beginning_offsets = AsyncMock()
        self.consumer.end_offsets = AsyncMock()
        self.consumer.getmany = AsyncMock(return_value={})

        consumer_patcher = patch(
            'app.main.AIOKafkaConsumer', return_value=self.consumer
        )
        consumer_patcher.start()
        self.addCleanup(consumer_patcher.stop)

        handle_patcher = patch('app.main.handle', new_callable=AsyncMock)
        self.handle = handle_patcher.start()
        self.addCleanup(handle_patcher.stop)

    def set_offsets(self, begin, end):
        self.consumer.beginning_offsets.return_value = {TP: begin}
        self.consumer.end_offsets.return_value = {TP: end}

    async def test_skips_replay_when_partition_fully_expired(self):
        self.set_offsets(begin=59, end=59)

        self.assertTrue(await main.initialize())

        self.consumer.seek.assert_not_called()
        self.consumer.getmany.assert_not_called()
        self.handle.assert_not_called()

    async def test_skips_replay_when_topic_never_used(self):
        self.set_offsets(begin=0, end=0)

        self.assertTrue(await main.initialize())

        self.consumer.seek.assert_not_called()
        self.consumer.getmany.assert_not_called()
        self.handle.assert_not_called()

    async def test_replays_last_message(self):
        self.set_offsets(begin=0, end=59)
        value = json.dumps(1234).encode()
        self.consumer.getmany.return_value = {TP: [MagicMock(value=value)]}

        self.assertTrue(await main.initialize())

        self.consumer.seek.assert_called_once_with(TP, 58)
        self.consumer.getmany.assert_awaited_once_with(
            TP,
            timeout_ms=main.STARTUP_REPLAY_TIMEOUT_SECONDS * 1000,
            max_records=1,
        )
        self.handle.assert_awaited_once_with(value)

    async def test_returns_when_replay_fetch_times_out(self):
        # The record at end - 1 can expire after the offsets were read.
        self.set_offsets(begin=0, end=59)
        self.consumer.getmany.return_value = {}

        with self.assertLogs(main.log, level='WARNING'):
            self.assertTrue(await main.initialize())

        self.consumer.seek.assert_called_once_with(TP, 58)
        self.handle.assert_not_called()


if __name__ == '__main__':
    unittest.main()
