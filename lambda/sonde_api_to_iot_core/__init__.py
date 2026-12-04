import json
import boto3
import zlib
import base64
import datetime
from email.utils import parsedate
import os
import re
from math import radians, degrees, sin, cos, atan2, sqrt, pi
import statistics
from collections import defaultdict
import time
import traceback
import sys

import base64
import gzip
from io import BytesIO

import config_handler

DROP_RATIO = 2

logs = boto3.client('logs')
sequenceToken = None
telmLogToken = None

def set_connection_header(request, operation_name, **kwargs):
    request.headers['Connection'] = 'keep-alive'

sns = boto3.client("sns",region_name="us-east-1")
sns.meta.events.register('request-created.sns', set_connection_header)

def log_telm(packets, stream_name):
    log_group_name = "/ingestion/telm"
    global telmLogToken
    if not telmLogToken:
        try:
            log_stream = logs.create_log_stream(
            logGroupName=log_group_name,
            logStreamName=stream_name
        )
        except: # ignore times we fail to create a log_stream - its probably already created
            pass
    try:
        response = logs.put_log_events(
            logGroupName=log_group_name,
            logStreamName=stream_name,
            logEvents=[
                {
                    'timestamp': time.time_ns() // 1_000_000,
                    'message': json.dumps(packet)
                } for packet in packets
            ]
        )
        telmLogToken = response['nextSequenceToken']
    except:
        traceback.print_exc()

def handle_error(message, event, stream_name):
    global sequenceToken
    print(message)
    if sequenceToken:
        response = logs.put_log_events(
            logGroupName='/ingestion',
            logStreamName=stream_name,
            logEvents=[
                {
                    'timestamp': time.time_ns() // 1_000_000,
                    'message': json.dumps(event)
                },
                {
                    'timestamp': time.time_ns() // 1_000_000,
                    'message': message
                },
            ],
            sequenceToken=sequenceToken
        )
        sequenceToken = response['nextSequenceToken']
    else:
        try:
            log_stream = logs.create_log_stream(
            logGroupName='/ingestion',
            logStreamName=stream_name
        )
        except: # ignore times we fail to create a log_stream - its probably already created
            pass
        response = logs.put_log_events(
            logGroupName='/ingestion',
            logStreamName=stream_name,
            logEvents=[
                {
                    'timestamp': time.time_ns() // 1_000_000,
                    'message': json.dumps(event)
                },
                {
                    'timestamp': time.time_ns() // 1_000_000,
                    'message': message
                },
            ]
        )
        sequenceToken = response['nextSequenceToken']

def z_check(data, threshold):
    outliers = []
    mean = statistics.mean(data)
    sd = statistics.stdev(data)
    for index, i in enumerate(data): 
        try:
            z = (i-mean)/sd # calculate z-score
        except ZeroDivisionError:
            continue
        if abs(z) > threshold:  # identify outliers
            outliers.append(index) # add to the empty list
    return outliers

# Earthmaths code by Daniel Richman (thanks!)
# Copyright 2012 (C) Daniel Richman; GNU GPL 3
def position_info(listener, balloon):
    """
    Calculate and return information from 2 (lat, lon, alt) tuples
    Returns a dict with:
     - angle at centre
     - great circle distance
     - distance in a straight line
     - bearing (azimuth or initial course)
     - elevation (altitude)
    Input and output latitudes, longitudes, angles, bearings and elevations are
    in degrees, and input altitudes and output distances are in meters.
    """

    # Earth:
    radius = 6371000.0

    (lat1, lon1, alt1) = listener
    (lat2, lon2, alt2) = balloon

    lat1 = radians(lat1)
    lat2 = radians(lat2)
    lon1 = radians(lon1)
    lon2 = radians(lon2)

    # Calculate the bearing, the angle at the centre, and the great circle
    # distance using Vincenty's_formulae with f = 0 (a sphere). See
    # http://en.wikipedia.org/wiki/Great_circle_distance#Formulas and
    # http://en.wikipedia.org/wiki/Great-circle_navigation and
    # http://en.wikipedia.org/wiki/Vincenty%27s_formulae
    d_lon = lon2 - lon1
    sa = cos(lat2) * sin(d_lon)
    sb = (cos(lat1) * sin(lat2)) - (sin(lat1) * cos(lat2) * cos(d_lon))
    bearing = atan2(sa, sb)
    aa = sqrt((sa ** 2) + (sb ** 2))
    ab = (sin(lat1) * sin(lat2)) + (cos(lat1) * cos(lat2) * cos(d_lon))
    angle_at_centre = atan2(aa, ab)
    great_circle_distance = angle_at_centre * radius

    # Armed with the angle at the centre, calculating the remaining items
    # is a simple 2D triangley circley problem:

    # Use the triangle with sides (r + alt1), (r + alt2), distance in a
    # straight line. The angle between (r + alt1) and (r + alt2) is the
    # angle at the centre. The angle between distance in a straight line and
    # (r + alt1) is the elevation plus pi/2.

    # Use sum of angle in a triangle to express the third angle in terms
    # of the other two. Use sine rule on sides (r + alt1) and (r + alt2),
    # expand with compound angle formulae and solve for tan elevation by
    # dividing both sides by cos elevation
    ta = radius + alt1
    tb = radius + alt2
    ea = (cos(angle_at_centre) * tb) - ta
    eb = sin(angle_at_centre) * tb
    elevation = atan2(ea, eb)

    # Use cosine rule to find unknown side.
    distance = sqrt((ta ** 2) + (tb ** 2) - 2 * tb * ta * cos(angle_at_centre))

    # Give a bearing in range 0 <= b < 2pi
    if bearing < 0:
        bearing += 2 * pi

    return {
        "listener": listener,
        "balloon": balloon,
        "listener_radians": (lat1, lon1, alt1),
        "balloon_radians": (lat2, lon2, alt2),
        "angle_at_centre": degrees(angle_at_centre),
        "angle_at_centre_radians": angle_at_centre,
        "bearing": degrees(bearing),
        "bearing_radians": bearing,
        "great_circle_distance": great_circle_distance,
        "straight_distance": distance,
        "elevation": degrees(elevation),
        "elevation_radians": elevation,
    }

# stolen from https://github.com/projecthorus/radiosonde_auto_rx/blob/master/auto_rx/auto_rx.py#L467
def telemetry_filter(telemetry):
    """Filter incoming radiosonde telemetry based on various factors,
        - Invalid Position
        - Invalid Altitude
        - Abnormal range from receiver.
        - Invalid serial number.
        - Abnormal date (more than 6 hours from utcnow)
    This function is defined within this script to avoid passing around large amounts of configuration data.
    """

    # Set these to the default return values here. 
    # These may be modified before return
    _telemetry_bad = False
    _telemetry_bad_desc = ""

    # First Check: zero lat/lon
    if (telemetry["lat"] == 0.0) and (telemetry["lon"] == 0.0):
        return ("errors",f"Zero Lat/Lon. Sonde { telemetry['serial']} does not have GPS lock.")

    max_altitude = 50000
    # Second check: Altitude cap.
    if telemetry["alt"] > max_altitude:
        _altitude_breach = telemetry["alt"] - max_altitude
        return ("errors",f"Sonde {telemetry['serial']} position breached altitude cap by {_altitude_breach}m.")

    if telemetry["alt"] == 0:
        return ("errors",f"Sonde {telemetry['serial']} altitude is exactly 0m. Position is likely incorrect")

    if "subtype" in telemetry and telemetry["subtype"] == "DL0UJ-12":
        return ("errors",f"sondehub.org is not for use with amateur balloons. Use amateur.sondehub.org instead.")

    if "humidity" in telemetry and telemetry["humidity"] < 0:
        return ("errors",f"Humidity {telemetry['humidity']} is below 0")

    if "pressure" in telemetry and telemetry["pressure"] < 0:
        return ("errors",f"Pressure {telemetry['pressure']} is below 0")

    # Third check: Number of satellites visible.
    if "sats" in telemetry:
        if telemetry["sats"] < 4: 
            return ("errors", f"Sonde {telemetry['serial']} can only see {telemetry['sats']} SVs - discarding position as bad.")

    max_radius = 1000
    # Fourth check - is the payload more than x km from our listening station.
    # Only run this check if a station location has been provided.
    if 'uploader_position' in telemetry and telemetry['uploader_position'] != None and telemetry['uploader_position'][0] != None and telemetry['uploader_position'][1] != None and telemetry['uploader_position'][2] != None and float(telemetry['uploader_position'][0]) != 0 and float(telemetry['uploader_position'][1]) != 0:
        # Calculate the distance from the station to the payload.
        _listener = (
            float(telemetry['uploader_position'][0]),
            float(telemetry['uploader_position'][1]),
            float(telemetry['uploader_position'][2])
        )
        _payload = (telemetry["lat"], telemetry["lon"], telemetry["alt"])
        # Calculate using positon_info function from rotator_utils.py
        _info = position_info(_listener, _payload)

        if _info["straight_distance"] > max_radius * 1000:
            _radius_breach = (
                _info["straight_distance"] / 1000.0 - max_radius
            )
            
            return ("errors", f"Sonde {telemetry['serial']} position breached radius cap by {_radius_breach:.1f} km.")

    if "heading" in telemetry and telemetry["heading"] > 360:
            return ("errors",f"Heading {telemetry['heading']} is above 360")

    # DateTime Check
    
    try:
        _delta_time = (
            datetime.datetime.now(datetime.UTC) - datetime.datetime.fromisoformat(telemetry["datetime"])
        ).total_seconds()
    except:
        return ("errors", f"Unable to parse time")

    sonde_time_threshold = 48
    future_time_threshold_seconds = 60
    if _delta_time < -future_time_threshold_seconds:
        return ("errors", f"Sonde reported time too far in the future. Either sonde time or system time is invalid. (Threshold: {future_time_threshold_seconds} seconds)")
    if abs(_delta_time) > (3600 * sonde_time_threshold):
        return ("errors", f"Sonde reported time too far from current UTC time. Either sonde time or system time is invalid. (Threshold: {sonde_time_threshold} hours)")

    # Payload Serial Number Checks
    _serial = telemetry["serial"]

    # Vaisala Serial Number checks
    vaisala_callsign_valid = False
    if "RS41" in telemetry["type"]:
        # Strict serial number match against the known vaisala format
        # Ref: https://www.vaisala.com/sites/default/files/documents/Vaisala-Radiosonde-RS41-serial-number-9.2024_0.pdf
        # M = 2016 (Unsure if there were RS41's made before this)
        # A = 2028, allowing up to C = 2030 for now.
        _strict_match = re.match(r"^[L-ZA-C](?:0[1-9]|[1-4][0-9]|5[0-3])[1-7][0-9]{4}$", _serial)

        if not _strict_match:
            # Match against our preferred 'modified' serial format:
            # https://github.com/projecthorus/sondehub-infra/wiki/Re%E2%80%90use-of-Recovered-Radiosondes#vaisala-rs41
            _wider_match = re.match(r"^[L-ZA-E](?:0[1-9]|[1-9][0-9])[0-9]{5}$", _serial)

            if _wider_match:
                # Matching this kind of makes the previous check pointless.
                # Maybe we should tag the modified serial number telemetry somehow? 
                vaisala_callsign_valid = True
        else:
            vaisala_callsign_valid = True

    elif "RS92" in telemetry["type"]:
        # Strict match against RS92 serial number format:
        # Ref: https://www.vaisala.com/sites/default/files/documents/Vaisala%20Radiosonde%20RS92%20Serial%20Number.pdf
        # Unsure on oldest manufacture year, so using A
        # N = 2017, year of last RS92 manufacture
        vaisala_callsign_valid = re.match(r"^[A-N](?:0[1-9]|[1-4][0-9]|5[0-3])[1-7][0-9]{4}$", _serial)

    elif telemetry["type"] in ["RD41", "RD94"]:
        # Don't know much about these. Accept any non-zero numeric value
        vaisala_callsign_valid = _serial != "000000000"

    else:
        vaisala_callsign_valid = False


    # M10 and M20 serial numbers follow the format ABB-C-DEEEE
    # - A: 0 to 9
    # - BB: 1 to 12
    # - C: 1 to 4 (mostly 2 or 3)
    # - D: 1 with M10, 0 with M20
    # - EEEE: 0000 to 9999
    if "M10" in telemetry["type"]:
        m10_callsign_valid = re.match(r"^[0-9](?:0[1-9]|1[0-2])-[1-4]-1[0-9]{4}$", _serial)
    else:
        m10_callsign_valid = False

    if "M20" in telemetry["type"]:
        m20_callsign_valid = re.match(r"^[0-9](?:0[1-9]|1[0-2])-[1-4]-0[0-9]{4}$", _serial)
    else:
        m20_callsign_valid = False


    # Just make sure we're not getting the 'xxxxxxxx' unknown serial from the DFM decoder (Which also includes PS-15 pilotsondes)
    # Also check for 'APRS-style' callsigns passed through to SondeHub (prefixed with a D)
    if "DFM" in telemetry["type"] or telemetry["type"] == "PS-15":
        dfm_callsign_valid = ("x" not in _serial) and ('D' not in _serial)
    else:
        dfm_callsign_valid = False

    # Check Meisei sonde callsigns for validity.
    # meisei_ims returns a callsign of IMS100-xxxxxx until it receives the serial number, so we filter based on the x's being present or not.
    if "IMS100" in telemetry["type"] or "RS11G" in telemetry["type"] or "iMS-100" in telemetry["type"] or "RS-11G" in telemetry["type"]:
        meisei_callsign_valid = "x" not in _serial
    else:
        meisei_callsign_valid = False

    if "MRZ" in telemetry["type"]:
        mrz_callsign_valid = "x" not in _serial
    else:
        mrz_callsign_valid = False

    if "C50" in telemetry["type"]:
        c50_callsign_valid = "x" not in _serial
    else:
        c50_callsign_valid = False

    # If Vaisala, DFMs, or a few other types, check the callsigns are valid. If iMet, LMS6, or a bunch of other types 
    # just pass it through - we get callsigns immediately and reliably from these.
    if not (
        vaisala_callsign_valid
        or dfm_callsign_valid
        or meisei_callsign_valid
        or mrz_callsign_valid
        or c50_callsign_valid
        or m10_callsign_valid
        or m20_callsign_valid
        or ("LMS" in telemetry["type"])
        or ("iMet" in telemetry["type"])
        or ("MTS01" in telemetry["type"])
        or ("WxR" in telemetry["type"])
        or ("CF-06" in telemetry["type"])
        or ("GTH6" in telemetry["type"])
    ):
        _id_msg = "Payload ID %s from Sonde type %s is invalid." % (telemetry["serial"], telemetry["type"])

        return ("errors", _id_msg)


    # Software allow-list - run this before doing any of the other checks.
    # Eventually we should expand this to include:
    #   - Minimum allowed version (and probably a reference to a suitable version parser function)
    #   - Allowed radiosonde types (or 'all')
    #   - Any fields we should strip from data (e.g. if we know there are issues with some data fields, like SNR or PTU)
    allowed_sonde_software = [
        "radiosonde_auto_rx",       # https://github.com/projecthorus/radiosonde_auto_rx/wiki
        "rdzTTGOsonde",             # https://github.com/dl9rdz/rdz_ttgo_sonde
        "dxlAPRS-SHUE",             # https://github.com/Eshco93/dxlAPRS-SHUE
        "SondeMonitor",             # https://www.coaa.co.uk/sondemonitor.htm
        "RS41Tracker",              # https://escursioni.altervista.org/Radiosonde/
        "SDRangel",                 # https://www.sdrangel.org/
        "OpenWebRX",                # https://github.com/luarvique/openwebrx
        "DsRS41Tracker",            # https://github.com/novarobot/DsRS41Tracker
        "OpenWXSDR",                # https://github.com/DL2MF/OpenWXSDR
        "SondeFox",                 # (no link)
        "rtlsdr_multisonde_go",     # (no link)
        "gsnext-rdz",               # (no link)
        "SondeChase"                # https://github.com/hieuha/CardputerZero-Sondechase
    ]

    if telemetry["software_name"] not in allowed_sonde_software:
        return ("not_supported", "This software is unknown to us! Please ask the software developer to refer to https://github.com/projecthorus/sondehub-infra/wiki/Sonde-Telemetry-Validation, then contact us at support@sondehub.org or on sondehub.org/go/discord for data validation.")
    
    # Software Version Checks for some software.
    if "iMet-4" ==  telemetry["type"] or "iMet-1" ==  telemetry["type"]:
        if telemetry["software_name"] == "radiosonde_auto_rx":
            if parse_autorx_version(telemetry["software_version"]) < (1,5,9): 
                return ("errors",f"Autorx version is out of date and doesn't handle iMet-1 and iMet-4 radiosondes correctly. Please update to 1.5.9 or later")
    if "M10" in telemetry["type"]:
        if telemetry["software_name"] == "dxlAPRS-SHUE":
            if parse_dxlaprs_shue_version(telemetry["software_version"]) < (1,1,2):
                return ("errors", f"dxlAPRS-SHUE versions below 1.1.2 due not send correct serial numbers for M10 radiosondes. Please update to 1.1.2 or later")
    if "DFM" in telemetry["type"]:
        if telemetry["software_name"] == "SondeMonitor":
            if parse_sondemonitor_version(telemetry["software_version"]) < (6,2,8,8): 
                return ("errors",f"SondeMonitor version is out of date and doesn't handle DFM radiosondes correctly. Please update to 6.2.8.8 or later")
        if telemetry["software_name"] == "rdzTTGOsonde":
            ttgo_branch, ttgo_version = parse_rdz_ttgo_version(telemetry["software_version"])
            if ttgo_branch not in ["main", "dev"]: # presume that this is fixed in the new named branch releases
                if ttgo_branch == "devel":
                    if ttgo_version < (20230427,0,0):
                        return ("errors",f"rdzTTGOsonde version is out of date and doesn't handle DFM radiosondes correctly. Please update to master 0.9.3, devel20230427 or later")
                elif ttgo_branch == "master":
                    if ttgo_version < (0,9,3):
                        return ("errors",f"rdzTTGOsonde version is out of date and doesn't handle DFM radiosondes correctly. Please update to master 0.9.3, devel20230427 or later")
                else:
                    return ("errors",f"rdzTTGOsonde branch and version was unable to be determined. We are unsure if this version handles DFM sondes correctly. Please update to master 0.9.3, devel20230427 or later")
        # Check if DFM17->DFM09 misid - https://github.com/projecthorus/sondehub-infra/issues/141
        # Updated this to catch DFM09 and DFM09P
        if ("subtype" in telemetry) and ("DFM09" in telemetry["subtype"]):
            try:
                dfm_serial_int = int(telemetry['serial'])
            except:
                return ("errors",f"DFM serial not a number")
            if dfm_serial_int > 22033000:
                telemetry['subtype'] = "DFM17"
                if 'temp' in telemetry:
                    telemetry['invalid_temp'] = telemetry.pop('temp')
                return ("warnings", f"This software likely misidentified this radiosonde as a DFM09 when it was likely a DFM17. Sondehub has rewritten the subtype to DFM17 and marked the temperature value as invalid")

    # block callsigns
    if telemetry["uploader_callsign"] in ["M00ON-5", "LEKUKU", "BS144", "Carlo-12", "GAB1", "FEJ-5", "KR001", "KR009", "S56FEJ-5"]:
        return ("errors", "Something is wrong with the data your station is uploading, please contact us so we can resolve what is going on. support@sondehub.org")

    # radiosonde_auto_rx - Block very old / bogus versions
    if telemetry["software_name"] == "radiosonde_auto_rx":
        if parse_autorx_version(telemetry["software_version"]) < (1,5,10): 
            return ("errors",f"This radiosonde_auto_rx version is out-of-date, please update!")
        if parse_autorx_version(telemetry["software_version"]) == (1,6,0): 
            return ("drop", "")

    # OpenWXSDR - Allow RS41, DFM, M10, M20 and RS92 uploads, as these have been verified. Block everything else.
    if 'OpenWXSDR' in telemetry["software_name"]:
        if parse_autorx_version(telemetry["software_version"]) < (1,0,62):
            return ("errors", "OpenWXSDR versions <1.0.62 are blocked - please update!") 

        if not telemetry["type"] in ["DFM", "M20", "M10", "RS92"]:
            # Removed RS41 on 2026-12-04 due to GPS<->UTC time issues.
            return ("not_supported", "OpenWXSDR uploads for some sonde types are blocked until data validation has been performed.")

    # 2026-06-11 - Block Non-RS41 data from OpenWebRX until we have proof of data quality.
    if 'OpenWebRX' in telemetry["software_name"]:
        if 'RS41' not in telemetry['type']:
            return ('not_supported', "Non-RS41 uploads from OpenWebRX are currently blocked until data quality analysis has been conducted.")

    # 2026-07-31 - rtlsdr_multisonde_go now allowed to upload RS41 data
    if 'rtlsdr_multisonde_go' in telemetry["software_name"]:
        if parse_autorx_version(telemetry["software_version"]) < (0,2,0):
            return ("errors", "rtlsdr_multisonde_go versions <0.2.0 are blocked - please update!") 

        if not telemetry["type"] in ["RS41"]:
            return ("not_supported", "rtlsdr_multisonde_go uploads for some sonde types are blocked until data validation has been performed.")

    # 2026-07-31 - SondeFox
    if 'SondeFox' in telemetry["software_name"]:
        if not telemetry["type"] in ["DFM", "RS41"]:
            return ("not_supported", "SondeFox uploads for some sonde types are blocked until data validation has been performed.")

    if "dev" in telemetry:
        return ("not_supported", "All checks passed however payload contained dev flag so will not be uploaded to the database")

    return (_telemetry_bad, _telemetry_bad_desc)

def parse_sondemonitor_version(version):
    try:
        m = re.search(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()])
    except:
        return (0,0,0,0)

def parse_autorx_version(version):
    try:
        m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()])
    except:
        return (0,0,0)

def parse_rdz_ttgo_version(version):
    try:
        # RDZ TTGO has two branches, master and devel, however there are also a bunch of other custom versions
        # devel20230829, master_v0.9.3, master_v0.9.2, devel20230427, devLZ20230812, devel20230829.NE, Alex_ver_2.7_M, multich_v3
        # in the cases that don't match develxxxx or master_vxxxx format we'll give a 0,0,0 version here
        m = re.search(r'([a-zA-Z_]+?)(?:_v)?(\d+)(?:\.(\d+))?(?:\.(\d+))?', version)
        return (m.groups()[0],tuple([int(x if x != None else 0) for x in m.groups()[1:]]))
    except:
        return ("unknown", (0,0,0))

def parse_dxlaprs_shue_version(version):
    try:
        m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()])
    except:
        return (0,0,0)

def post(payload):
    compressed = BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode='w') as f:
        f.write(json.dumps(payload).encode('utf-8'))
    payload = base64.b64encode(compressed.getvalue()).decode("utf-8")
    sns.publish(
                TopicArn=config_handler.get("SNS","TOPIC"),
                Message=payload
    )

def upload(event, context, orig_event):
    if "isBase64Encoded" in event and event["isBase64Encoded"] == True:
        event["body"] = base64.b64decode(event["body"])
    if (
        "content-encoding" in event["headers"]
        and event["headers"]["content-encoding"] == "gzip"
    ):
        event["body"] = zlib.decompress(event["body"], 16 + zlib.MAX_WBITS)
    time_delta = None
    if "date" in event["headers"]:
        try:
            time_delta_header = event["headers"]["date"]
            time_delta = (
                datetime.datetime(*parsedate(time_delta_header)[:7])
                - datetime.datetime.fromtimestamp(event["requestContext"]["timeEpoch"]/1000, datetime.UTC)
            ).total_seconds()
        except:
            pass
    # check if event is an array
    payloads = json.loads(event["body"])
    if type(payloads) != list:
        raise TypeError("Expecting list of payloads")
    to_sns = []
    first = False
    errors = []
    warnings = []
    not_supported = []

    # perform z check
    payload_serials = defaultdict(list)
    for payload in payloads:
        payload_serials[payload['serial']].append(payload)
    # rebuild payloads with the outliers marked
    payloads = []
    for serial in payload_serials:
        check_data = payload_serials[serial]
        if len(check_data) > 10: # need at least 10 payloads to be useful
            lats = [ x['lat'] for x in check_data ]
            lons = [ abs(x['lon']) for x in check_data ]
            alts = [ x['alt'] for x in check_data ]
            lat_outliers = z_check(lats, 3)
            lon_outliers = z_check(lons, 3)
            alt_outliers = z_check(alts, 3)
            if lat_outliers or lon_outliers or alt_outliers:
                pass
                #handle_error(f"Outlier check detected outlier, serial: {check_data[0]['serial']}", orig_event, context.log_stream_name)
            for index in lat_outliers:
                payload_serials[serial][index]["lat_outlier"] = True
            for index in lon_outliers:
                payload_serials[serial][index]["lon_outliers"] = True
            for index in alt_outliers:
                payload_serials[serial][index]["alt_outliers"] = True
        elif "DFM" in check_data[0]["type"] or "iMS-100" in check_data[0]["type"]: # if the sonde is a DFM/iMS-100 and there's not enough payloads to perform z check then bail out
            fail_dfm = False
            for data in check_data:
                if data['alt'] > 2500:
                    fail_dfm = True
            if fail_dfm == True:
                [x.update(dfm_failure=True) for x in payload_serials[serial]]


        # Perform dropping of data to save $$$
        sorted(payload_serials[serial], key=lambda d: d['datetime'])
        del payload_serials[serial][1:-1:DROP_RATIO]

        #generate error messages and regenerate payload list of bad data removed
        for payload in payload_serials[serial]:
            if "alt_outliers" in payload or "lon_outliers" in payload or "lat_outlier" in payload:
                errors.append({
                    "error_message": f"z-check failed - payload GPS may not be valid for {payload['serial']}.",
                    "payload": payload
                })
            elif "dfm_failure" in payload:
                errors.append({
                    "error_message": f"DFM/iMS-100 radiosonde above 1000 and not enough data to perform z-check. Not adding DB to protect against double frequency usage.",
                    "payload": payload
                })
            else:
                payloads.append(payload)


    for payload in payloads:
        if "user-agent" in event["headers"]:
            event["time_server"] = datetime.datetime.now(datetime.UTC).isoformat()
            payload["user-agent"] = event["headers"]["user-agent"]
        payload["position"] = f'{payload["lat"]},{payload["lon"]}'
        status, message = telemetry_filter(payload)

        if status == "warnings":
            warnings.append({
                "warning_message": message,
                "payload": payload
            })

        if status == "not_supported":
            not_supported.append(payload)
        
        if status in ["errors","not_supported"]:
            errors.append({
                "error_message": message,
                "payload": payload
            })
        elif status == "drop":
            # Silently drop these packets
            continue
        else:
            if time_delta:
                payload["upload_time_delta"] = time_delta
            if "uploader_position" in payload:
                if not payload["uploader_position"]:
                    payload.pop("uploader_position")
                elif payload['uploader_position'][0] == None or payload['uploader_position'][1] == None:
                    payload.pop("uploader_position")
                else:
                    (payload["uploader_alt"], payload["uploader_position"]) = (
                        payload["uploader_position"][2],
                        f"{payload['uploader_position'][0]},{payload['uploader_position'][1]}",
                    )

            to_sns.append(payload)
    if not_supported:
        log_telm(not_supported, context.log_stream_name)
    # if to_sns:
    #     last = to_sns.pop()
    #     to_sns = to_sns[::3]
    #     to_sns.append(last)
    if len(to_sns) > 0:
        post(to_sns)
    return errors, warnings
def lambda_handler(event, context):
    orig_event = event.copy()
    try:
        try:
            errors, warnings = upload(event, context, orig_event)
        except zlib.error:
            response = {"statusCode": 400, "body": "Could not decompress"}
            handle_error(json.dumps(response), orig_event, context.log_stream_name)
            return response
        except json.decoder.JSONDecodeError:
            response = {"statusCode": 400, "body": "Not valid json"}
            handle_error(json.dumps(response), orig_event, context.log_stream_name)
            return response
        except TypeError as e:
            response = {"statusCode": 400, "body": str(e)}
            handle_error(json.dumps(response), orig_event, context.log_stream_name)
            return response            
        error_message = {
            "message": "some or all payloads could not be processed",
            "errors": errors,
            "warnings": warnings
        }
        if errors or warnings:
            output = {
                "statusCode": 202, 
                "body": json.dumps(error_message),
                "headers": {
                    "content-type": "application/json"
                }
            }
            #handle_error(json.dumps(output), orig_event, context.log_stream_name)
            return output
        else:
            return {"statusCode": 200, "body": "^v^ telm logged"}
    except:
        exc_type, exc_value, exc_traceback = sys.exc_info()
        handle_error("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)), orig_event, context.log_stream_name)
        return {"statusCode": 400, "body": "Error processing request. Check payloads format."}

