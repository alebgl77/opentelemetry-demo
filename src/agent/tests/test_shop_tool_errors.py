# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

import unittest
from unittest.mock import patch

import httpx
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import StatusCode

from src.shared import tools


class ShopToolErrorTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        provider = TracerProvider()
        self.addCleanup(provider.shutdown)
        self.tracer = provider.get_tracer(__name__)

    async def invoke(self, func, args, handler):
        name = func.__name__
        attributes = {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name}
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with (
            self.tracer.start_as_current_span(
                f"execute_tool {name}", attributes=attributes
            ) as span,
            patch.object(httpx, "AsyncClient", return_value=client),
            patch.object(tools, "tool_call_counter") as counter,
        ):
            result = await func(*args)
        counter.add.assert_called_once_with(1, {"gen_ai.tool.name": name})
        return result, span

    async def test_failed_calls_and_successful_retries(self):
        def timeout(request):
            raise httpx.ReadTimeout("slow", request=request)

        for func, args in (
            (tools.add_to_cart, ("user", "sku")),
            (tools.get_cart, ("user",)),
            (tools.empty_cart, ("user",)),
            (tools.list_products, ()),
            (tools.get_product, ("sku",)),
            (tools.checkout, ({"userId": "user"},)),
            (tools.get_supported_currencies, ()),
            (tools.get_recommendations, ("sku",)),
            (tools.get_shipping_quote, ([{"productId": "sku"}], "USD", {})),
        ):
            with self.subTest(tool=func.__name__):
                message, failed = await self.invoke(func, args, timeout)
                self.assertIn("slow", message)
                self.assertEqual(failed.status.status_code, StatusCode.ERROR)
                self.assertEqual(failed.attributes["error.type"], "ReadTimeout")

                result, success = await self.invoke(
                    func, args, lambda _, body=message: httpx.Response(200, json=body)
                )
                self.assertEqual(result, message)
                self.assertNotEqual(success.status.status_code, StatusCode.ERROR)
                self.assertNotIn("error.type", success.attributes)

    async def test_http_errors_returned_without_raising(self):
        for func, args in (
            (tools.checkout, ({"userId": "user"},)),
            (tools.get_shipping_quote, ([{"productId": "sku"}], "USD", {})),
        ):
            with self.subTest(tool=func.__name__):
                result, span = await self.invoke(
                    func, args, lambda _: httpx.Response(503, text="unavailable")
                )
                self.assertIn("HTTP 503", result)
                self.assertIn("unavailable", result)
                self.assertEqual(span.status.status_code, StatusCode.ERROR)
                self.assertEqual(span.attributes["error.type"], "503")

    async def test_invalid_shipping_items(self):
        for item in (None, {}):
            with self.subTest(item=item):
                result, span = await self.invoke(
                    tools.get_shipping_quote, ([item], "USD", {}), self.fail
                )
                self.assertIn("Error fetching shipping quote", result)
                self.assertEqual(span.status.status_code, StatusCode.ERROR)
                self.assertEqual(span.attributes["error.type"], "invalid_item")
