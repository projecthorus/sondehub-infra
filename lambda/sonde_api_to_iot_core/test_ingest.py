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

config_handler.get = MagicMock(return_value="test")
config_handler.get("SNS","TOPIC")

example_body = [{
    "software_name": "radiosonde_auto_rx", 
    "software_version": "2.0.0", 
    "uploader_callsign": "a", 
    "uploader_position": [53.23764, 7.74426, 7.0], 
    "uploader_antenna": "5/8-Wave-J-Pole",
    "time_received": "2023-01-22T22:48:43.208780Z",
    "datetime": "2023-06-13T00:48:41.000000Z",
    "manufacturer": "Vaisala", 
    "type": "RS41", 
    "serial": "U1440085",
    "frame": 1759, 
    "lat": 53.706667, 
    "lon": 7.146944, 
    "alt": 1295.7,
    "vel_v": 5.5, 
    "vel_h": 6.2,
    "heading": 222.0,
    "sats": 10, 
    "batt": 2.9, 
    "frequency": 404.1, 
    "rssi": 70.9,
    "temp": 10
}]

def compress_payload(payload):
    compressed = BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode='w') as f:
        f.write(json.dumps(payload).encode('utf-8'))
    compressed.seek(0)
    bbody = base64.b64encode(compressed.read()).decode("utf-8")
    output = {
        "version": "2.0",
        "routeKey": "PUT /sondes/telemetry",
        "rawPath": "/sondes/telemetry",
        "rawQueryString": "",
        "headers": {
            "accept": "*/*",
            "accept-encoding": "gzip, deflate",
            "content-encoding": "gzip",
            "content-length": "2135",
            "content-type": "application/json",
            "host": "api.v2.sondehub.org",
            "user-agent": "autorx-1.4.1-beta4",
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
                "path": "/sondes/telemetry",
                "protocol": "HTTP/1.1",
                "sourceIp": "103.107.130.22",
                "userAgent": "autorx-1.4.1-beta4",
            },
            "requestId": "Z_NJvh0RoAMEJaw=",
            "routeKey": "PUT /sondes/telemetry",
            "stage": "$default",
            "time": "31/Jan/2021:00:10:25 +0000",
            "timeEpoch": 1612051825409,
        },
        "body": bbody,
        "isBase64Encoded": True,
    }
    return output

logs.put_log_events = MagicMock(return_value={'nextSequenceToken':1})
logs.create_log_stream = MagicMock(return_value={'nextSequenceToken':1})

class TestIngestion(unittest.TestCase):
    def setUp(self):
        sns.publish = MagicMock() # we reset the mock for every time so we can assert correctly if its called - this won't work when doing parallel testing

    # Upload with a time out of our allowed range
    def test_report_time_too_late(self):
        payload = copy.deepcopy(example_body)
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")
        self.assertEqual(body_decode["errors"][0]["error_message"],"Sonde reported time too far from current UTC time. Either sonde time or system time is invalid. (Threshold: 48 hours)")

    # Control test
    def test_good_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    # rdz_ttgo_sonde version checks (lots of these!)
    def test_good_ttgo_devel_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "devel20230829"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def dev20250523test_good_ttgo_master_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "master_v0.9.3"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_good_ttgo_devel_payload_new_name(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "dev20250523"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_good_ttgo_main_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "main1234"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_ttgo_devel_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "devel20230104"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_bad_ttgo_master_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "master_v0.9.2"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_weird_ttgo_branch_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rdzTTGOsonde" 
        payload[0]["software_version"] = "multich_v3"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # dxlAPRS-SHUE version checks
    def test_good_dxlaprsshue_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "dxlAPRS-SHUE" 
        payload[0]["software_version"] = "1.1.2"
        payload[0]["type"] = "M10"
        payload[0]["serial"] = "501-2-10443"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_good_dxlaprsshue_removed_field(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "dxlAPRS-SHUE" 
        payload[0]["software_version"] = "1.1.2"
        payload[0]["type"] = "RS41"
        payload[0]["serial"] = "X1234567"
        payload[0]["humidity"] = 10.0 # How do we test this has been removed?
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)
        sns_call = json.loads(zlib.decompress(base64.b64decode(sns.publish.call_args_list[0][1]['Message']), 16 + zlib.MAX_WBITS))
        self.assertNotIn("humidity",sns_call[0])

    def test_bad_dxlaprsshue_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "dxlAPRS-SHUE" 
        payload[0]["software_version"] = "1.0.2"
        payload[0]["type"] = "M10"
        payload[0]["serial"] = "501-2-10443"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # SondeMonitor version checks
    def test_good_sondemonitor_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "SondeMonitor" 
        payload[0]["software_version"] = "6.2.8.8"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_sondemonitor_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "SondeMonitor" 
        payload[0]["software_version"] = "6.2.8.7"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # radiosonde_auto_rx version checks
    def test_good_autorx_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "radiosonde_auto_rx" 
        payload[0]["software_version"] = "1.8.2"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_dropped_autorx_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "radiosonde_auto_rx" 
        payload[0]["software_version"] = "1.6.0"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        #sns.publish.assert_called() # This will never get called in this test
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_autorx_version(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "radiosonde_auto_rx" 
        payload[0]["software_version"] = "1.5.8"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # OpenWXSDR version / type checks
    def test_good_openwxsdr_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "OpenWXSDR" 
        payload[0]["software_version"] = "1.0.62"
        payload[0]["type"] = "M10"
        payload[0]["serial"] = "501-2-10440"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    # def test_good_openwxsdr_newer_payload(self):
    #     payload = copy.deepcopy(example_body)
    #     payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
    #     payload[0]["software_name"] = "OpenWXSDR" 
    #     payload[0]["software_version"] = "2.0.62"
    #     payload[0]["type"] = "RS41"
    #     payload[0]["serial"] = "R1234567"
    #     output = lambda_handler(compress_payload(payload), fakeContext())
    #     sns.publish.assert_called()
    #     self.assertEqual(output["body"], "^v^ telm logged")
    #     self.assertEqual(output["statusCode"], 200)

    def test_bad_openwxsdr_version(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "OpenWXSDR" 
        payload[0]["software_version"] = "1.0.52"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_bad_openwxsdr_type(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "OpenWXSDR" 
        payload[0]["software_version"] = "1.0.62"
        payload[0]["type"] = "MRZ"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # rtlsdr_multisonde_go version / type checks
    def test_good_rtlsdr_multisonde_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rtlsdr_multisonde_go" 
        payload[0]["software_version"] = "0.2.0"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_rtlsdr_multisonde_version(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rtlsdr_multisonde_go"
        payload[0]["software_version"] = "0.1.0"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_bad_rtlsdr_multisonde_type(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "rtlsdr_multisonde_go" 
        payload[0]["software_version"] = "0.2.0"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # SondeFox
    def test_good_sondefox_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "SondeFox" 
        payload[0]["software_version"] = "0.15.5"
        payload[0]["type"] = "DFM"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_sondefox_type(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "SondeFox" 
        payload[0]["software_version"] = "0.8.14"
        payload[0]["type"] = "M20"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # Generic test for software not on our allow list.
    def test_bad_software_allow_list(self):
        logs.put_log_events = MagicMock(return_value={'nextSequenceToken':1}) # should probably do this a better way
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["software_name"] = "radioslop_decoder" 
        payload[0]["software_version"] = "1.3.37"
        payload[0]["type"] = "RS41"
        output = lambda_handler(compress_payload(payload), fakeContext())
        logs.put_log_events.assert_called_once()
        self.assertEqual(logs.put_log_events.mock_calls[0][2]['logGroupName'],"/ingestion/telm")
        self.assertEqual(json.loads(logs.put_log_events.mock_calls[0][2]['logEvents'][0]['message'])['software_name'],'radioslop_decoder')
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # DFM09/DFM17/PS-15 Mis-Identification
    def test_dfm_misid_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "DFM"
        payload[0]["subtype"] = "DFM09"
        payload[0]["serial"] = "23068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(output["statusCode"], 202)
        self.assertEqual(body_decode["warnings"][0]["warning_message"], "This software likely misidentified this radiosonde as a DFM09 when it was likely a DFM17. Sondehub has rewritten the subtype to DFM17 and marked the temperature value as invalid")
        sns_call = json.loads(zlib.decompress(base64.b64decode(sns.publish.call_args_list[0][1]['Message']), 16 + zlib.MAX_WBITS))
        self.assertEqual("DFM17", sns_call[0]["subtype"])
        self.assertNotIn("temp", sns_call[0])
        self.assertIn("invalid_temp", sns_call[0])

    def test_dfm09p_misid_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "DFM"
        payload[0]["subtype"] = "DFM09P"
        payload[0]["serial"] = "23068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(output["statusCode"], 202)
        self.assertEqual(body_decode["warnings"][0]["warning_message"], "This software likely misidentified this radiosonde as a DFM09 when it was likely a DFM17. Sondehub has rewritten the subtype to DFM17 and marked the temperature value as invalid")
        sns_call = json.loads(zlib.decompress(base64.b64decode(sns.publish.call_args_list[0][1]['Message']), 16 + zlib.MAX_WBITS))
        self.assertEqual("DFM17", sns_call[0]["subtype"])
        self.assertNotIn("temp", sns_call[0])
        self.assertIn("invalid_temp", sns_call[0])

    def test_dfm_09id_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "DFM"
        payload[0]["subtype"] = "DFM09"
        payload[0]["serial"] = "21068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_ps15_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "PS-15"
        payload[0]["subtype"] = "PS-15"
        payload[0]["serial"] = "21068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)


    # DropSonde tests
    def test_rd41_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RD41"
        payload[0]["serial"] = "21068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)
    def test_rd94_payload(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RD94"
        payload[0]["serial"] = "21068595"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)
    def test_rd41_payload_no_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RD41"
        payload[0]["serial"] = "000000000"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")
    def test_rd94_payload_no_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RD94"
        payload[0]["serial"] = "000000000"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # C50 serial checks
    def test_c50_payload_invalid_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "C50"
        payload[0]["serial"] = "C50-xxxx"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")


    # RS41 Serial Number Checks
    # We test a 'good' RS41 serial further up in the good payload test
    def test_bad_rs41_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RS41"
        payload[0]["serial"] = "X0000001"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_bad_rs41_serial2(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RS41"
        payload[0]["serial"] = "G1234567"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_modified_rs41_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RS41"
        payload[0]["serial"] = "X5310001"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    # RS92 Serial Number Checks
    def test_good_rs92_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RS92"
        payload[0]["serial"] = "M1234567"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_rs92_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "RS92"
        payload[0]["serial"] = "X1234567"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # M20 Serial Number Checks
    def test_good_m20_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "M20"
        payload[0]["serial"] = "607-2-01073"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_m20_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "M20"
        payload[0]["serial"] = "607-9-01073"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    def test_bad_m20_serial2(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "M20"
        payload[0]["serial"] = "MEC700195"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")

    # M10 Serial Number Checks
    def test_good_m10_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "M10"
        payload[0]["serial"] = "501-2-10440"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_called()
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)

    def test_bad_m10_serial(self):
        payload = copy.deepcopy(example_body)
        payload[0]["datetime"] = datetime.datetime.now(datetime.UTC).isoformat()
        payload[0]["type"] = "M10"
        payload[0]["serial"] = "501-2-00440"
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns.publish.assert_not_called()
        body_decode = json.loads(output["body"])
        self.assertEqual(body_decode["message"], "some or all payloads could not be processed")


    # Dropping payload tests
    def test_dropping_2_payload(self):
        payload = copy.deepcopy(example_body) 
        ref_time = datetime.datetime.now(datetime.UTC)
        payload[0]["datetime"] = ref_time.isoformat()
        payload.append(dict(payload[0])) 
        payload[1]["datetime"] = (ref_time-datetime.timedelta(seconds=1)).isoformat()
        payload.append(dict(payload[0]))
        payload[2]["datetime"] = (ref_time-datetime.timedelta(seconds=2)).isoformat()
        payload.append(dict(payload[0])) 
        payload[3]["datetime"] = (ref_time-datetime.timedelta(seconds=3)).isoformat()
        payload.append(dict(payload[0])) 
        payload[4]["datetime"] = (ref_time-datetime.timedelta(seconds=4)).isoformat()
        payload.append(dict(payload[0]))
        payload[5]["datetime"] = (ref_time-datetime.timedelta(seconds=5)).isoformat()
        print([x['datetime'] for x in payload])
        output = lambda_handler(compress_payload(payload), fakeContext())
        sns_call = json.loads(zlib.decompress(base64.b64decode(sns.publish.call_args_list[0][1]['Message']), 16 + zlib.MAX_WBITS))
        print([x['datetime'] for x in sns_call])
        self.assertIn(payload[0]["datetime"], [x['datetime'] for x in sns_call])
        self.assertNotIn(payload[1]["datetime"], [x['datetime'] for x in sns_call])
        self.assertIn(payload[2]["datetime"], [x['datetime'] for x in sns_call])
        self.assertNotIn(payload[3]["datetime"], [x['datetime'] for x in sns_call])
        self.assertIn(payload[4]["datetime"], [x['datetime'] for x in sns_call])
        self.assertIn(payload[5]["datetime"], [x['datetime'] for x in sns_call])
        self.assertEqual(len(sns_call), 4)
 
        self.assertEqual(output["body"], "^v^ telm logged")
        self.assertEqual(output["statusCode"], 200)
if __name__ == '__main__':
    unittest.main()