"""Linux BlueZ D-Bus discovery, L2CAP SDP channel resolution, and RFCOMM client."""

from .discovery import BtDeviceDiscovery, BtPairedDevice
from .rfcomm import BtRfcommClient
from .sdp import SdpServiceInfo, parse_sdp_records_for_rfcomm, resolve_rfcomm_channel

__all__ = [
    "BtDeviceDiscovery",
    "BtPairedDevice",
    "BtRfcommClient",
    "SdpServiceInfo",
    "parse_sdp_records_for_rfcomm",
    "resolve_rfcomm_channel",
]
