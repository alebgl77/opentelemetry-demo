# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

import unittest
from unittest.mock import patch

import httpx

from src.shared import tools


class ToolTimeoutTest(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_details(self):
        for error, detail in (
            (httpx.ReadTimeout(""), "ReadTimeout"),
            (httpx.ConnectTimeout(""), "ConnectTimeout"),
            (httpx.ReadTimeout("upstream timed out"), "upstream timed out"),
        ):
            with self.subTest(error=error):

                def timeout(request, exc=error):
                    raise exc

                client = httpx.AsyncClient(transport=httpx.MockTransport(timeout))
                with patch.object(httpx, "AsyncClient", return_value=client):
                    result = await tools.get_ads("travel")
                self.assertEqual(result, f"Error fetching ads: {detail}")
