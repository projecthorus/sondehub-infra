import sys
from dataclasses import dataclass
from typing import Optional
import re 
import logging

sys.path.insert(0,"sonde_api_to_iot_core/vendor/pyyaml-6.0.4/lib")

import yaml
from yaml import Loader, Dumper


def parse_threenumber_version(version):
    try:
        m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()])
    except:
        return (0,0,0)

def check_fournumber_version(version,min_version):
    min_version = tuple(min_version)
    try:
        m = re.search(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()]) >= min_version
    except:
        return False

def check_threenumber_version(version,min_version):
    min_version = tuple(min_version)
    try:
        return parse_threenumber_version(version) >= min_version
    except:
        return False

def check_rdz_ttgo_version(version,min_version):
    try:
        # RDZ TTGO has two branches, master and devel, however there are also a bunch of other custom versions
        # devel20230829, master_v0.9.3, master_v0.9.2, devel20230427, devLZ20230812, devel20230829.NE, Alex_ver_2.7_M, multich_v3
        # in the cases that don't match develxxxx or master_vxxxx format we'll give a 0,0,0 version here
        m = re.search(r'([a-zA-Z_]+?)(?:_v)?(\d+)(?:\.(\d+))?(?:\.(\d+))?', version)
        branch = m.groups()[0]
        branch_version = tuple([int(x if x != None else 0) for x in m.groups()[1:]])
        return branch_version >= tuple(min_version[branch])
    except:
        return False

def check_dxlaprs_shue_version(version,min_version):
    min_version = tuple(min_version)
    try:
        m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', version)
        return tuple([int(x if x != None else 0) for x in m.groups()]) >= min_version
    except:
        return False

@dataclass
class Software():
    version_parser: function
    minimum_version: list | dict
    types: dict
    removed_fields: Optional[list[str]] = None
    url: Optional[str] = None

        
    def __post_init__(self):
        self.version_checker = {
            "fournumber_version": check_fournumber_version,
            "rdz_ttgo_version": check_rdz_ttgo_version,
            "dxlaprs_shue_version": check_dxlaprs_shue_version,
            "threenumber_version": check_threenumber_version
        }[self.version_parser]


def is_min_version(software_name, software_version, radiosonde_type):
    software = software_versions[software_name]
    if radiosonde_type not in software.types:
        logging.warning(f"Software ({software_name}) not validated for this radiosonde type ({radiosonde_type}).")
        return False

    min_version = software.types[radiosonde_type] or software.minimum_version
    logging.warning(f"Software ({software_name}) is too old ({software_version}) for ({radiosonde_type}). Min version {min_version}")
    return software.version_checker(software_version,min_version)
        


with open("software_versions.yaml", "r") as f:
    software_versions = {
        k: Software(**v)
        for k, v in yaml.load(f, Loader=Loader).items()
    }
