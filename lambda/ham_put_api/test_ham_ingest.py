# Testing for ham_put_api
from . import *

import unittest
from unittest.mock import MagicMock, patch

# mock out context
class fakeContext:
    def __init__(self):
        self.log_stream_name = str(uuid.uuid4())

import json
import base64
import gzip
import uuid
import datetime
import copy
from io import BytesIO

config_handler.get = MagicMock(return_value="test")
config_handler.get("SNS","TOPIC")

# Bare minimum payload, which we can modify for tests
example_body = [
    {
    "payload_callsign": "HORUS_TEST",
    "datetime":"2026-12-12T15:13:38.000000Z",
    "lat": -34.0,
    "lon": -138.0,
    "alt": 1000,
    "batt": 3.0,
    "modulation": "Horus Binary v3",
    "snr": 20.0,
    "software_name": "Horus-GUI",
    "software_version": "0.6.1.1",
    "uploader_callsign": "VK5QI",
    "uploader_position":"-34.7,138.6",
    "uploader_alt": 0,
}
]

def compress_payload(payload):
    compressed = BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode='w') as f:
        f.write(json.dumps(payload).encode('utf-8'))
    compressed.seek(0)
    bbody = base64.b64encode(compressed.read()).decode("utf-8")
    output = {
        "version": "2.0",
        "routeKey": "PUT /amateur/telemetry",
        "rawPath": "/amateur/telemetry",
        "rawQueryString": "",
        "headers": {
            "accept": "*/*",
            "accept-encoding": "gzip, deflate",
            "content-encoding": "gzip",
            "content-length": "2135",
            "content-type": "application/json",
            "host": "api.v2.sondehub.org",
            "user-agent": "horusdemodlib",
            "x-amzn-trace-id": "Root=1-6015f571-6aef2e73165042d53fcc317a",
            "x-forwarded-for": "103.107.130.22",
            "x-forwarded-port": "443",
            "x-forwarded-proto": "https",
            "date": "Sun, 31 Jan 2021 00:21:45 GMT",
        },
        "requestContext": {
            "accountId": "143841941773",
            "apiId": "r03szwwq41",
            "domainName": "api.v2.sondehub.org",
            "domainPrefix": "api",
            "http": {
                "method": "PUT",
                "path": "/amateur/telemetry",
                "protocol": "HTTP/1.1",
                "sourceIp": "103.107.130.22",
                "userAgent": "horusdemodlib",
            },
            "requestId": "Z_NJvh0RoAMEJaw=",
            "routeKey": "PUT /amateur/telemetry",
            "stage": "$default",
            "time": "31/Jan/2021:00:10:25 +0000",
            "timeEpoch": 1612051825409,
        },
        "body": bbody,
        "isBase64Encoded": True,
    }
    return output


class TestHamIngestion(unittest.TestCase):
    def setUp(self):
        sns.publish = MagicMock() # we reset the mock for every time so we can assert correctly if its called - this won't work when doing parallel testing

    # Control test
    def test_good_ham_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)
        sns_call = json.loads(sns.publish.call_args_list[0][1]['Message'])
        self.assertNotIn("telemetry_hidden", sns_call[0])
        self.assertIn("payload_callsign", sns_call[0])
        self.assertIn("lat", sns_call[0])
        self.assertIn("lon", sns_call[0])

    def test_missing_field_ham_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0].pop("software_name")
        output = lambda_handler(compress_payload(payload), fakeContext())
        # publish gets called anyway? but with no payloads
        #sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(output["statusCode"], 202)
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed or have warnings")
        sns_call = json.loads(sns.publish.call_args_list[0][1]['Message'])
        # This result in an empty array passed to publish
        self.assertEqual(0, len(sns_call))

    def test_testing_payload_ham_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["payload_callsign"] = "4FSKTEST"
        output = lambda_handler(compress_payload(payload), fakeContext())
        # publish gets called anyway? but with no payloads
        #sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(output["statusCode"], 202)
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed or have warnings")
        self.assertEqual(body_decode["warnings"][0]["warning_message"], "Payload telemetry flagged as hidden due to a testing or default payload/uploader callsign being used.")
        sns_call = json.loads(sns.publish.call_args_list[0][1]['Message'])
        self.assertIn("telemetry_hidden", sns_call[0])

    def test_horusdemodlib_variant_ham_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "somethingslop-horusdemodlib"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_horus_software_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "horusslop"
        output = lambda_handler(compress_payload(payload), fakeContext())
        # publish gets called anyway? but with no payloads
        #sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(output["statusCode"], 202)
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed or have warnings")
        self.assertEqual(body_decode["warnings"][0]["warning_message"], "Payload telemetry flagged as hidden due to an unknown decoder being used.")
        sns_call = json.loads(sns.publish.call_args_list[0][1]['Message'])
        self.assertIn("telemetry_hidden", sns_call[0])


if __name__ == '__main__':
    unittest.main()
