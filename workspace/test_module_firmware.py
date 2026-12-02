import hashlib
import unittest
from unittest.mock import Mock
from module_firmware import check_live_product, inspect_image, transfer


class FirmwareTests(unittest.TestCase):
    def test_validate_container_and_target(self):
        meta = b'UBX-OTA-FILE' + bytes.fromhex('10000004') + b'V2'.ljust(16, b'\0') + (2).to_bytes(4, 'big')
        payload = b'test firmware'
        image = meta + hashlib.md5(meta + payload).digest() + bytes(12) + payload
        self.assertEqual(inspect_image(image, 'SENSE_CUBE'), dict(product='SenseCube', product_id=0x10000004, version='V2', version_code=2, size=len(payload)))
        for data, target in [(image, 'KNOB_KEY'), (image[:-1], 'SENSE_CUBE'), (b'', 'SENSE_CUBE')]:
            with self.assertRaises(ValueError):
                inspect_image(data, target)

    def test_live_product_and_target_must_match(self):
        image = bytes(12) + bytes.fromhex('10000004')
        stream = Mock()
        ack = dict(serialNo='A1', deviceId=0, propertyId=0, result=0x10000004)
        stream.query.return_value = ack
        check_live_product(stream, 'A1', image)
        for override in [dict(result=0x10000002), dict(result=None), dict(serialNo='A2'), dict(propertyId=5)]:
            stream.query.return_value = dict(ack, **override)
            with self.assertRaises(ValueError):
                check_live_product(stream, 'A1', image)

    def test_acknowledged_packets(self):
        for gateway, size in [('can', 200), ('mesh', 32)]:
            stream = Mock()
            stream.query.return_value = dict(epSn='A1', err=0)
            payload = bytes(range(size)) + b'x'
            progress = Mock()
            transfer(stream, 'A1', gateway, payload, progress)
            calls = [call.args for call in stream.query.call_args_list]
            self.assertEqual(calls, [
                (30400, dict(gatewayType=gateway, epSn='A1', fileSize=len(payload), packSize=size,
                             fileMD5=hashlib.md5(payload).hexdigest().upper())),
                (30401, dict(gatewayType=gateway, packNumber=0, isEndPack=False, data=payload[:-1].hex().upper())),
                (30401, dict(gatewayType=gateway, packNumber=1, isEndPack=True, data='78'))])
            progress.assert_called_with(len(payload), len(payload))

    def test_mismatch_and_error_stop_transfer(self):
        for ack in [dict(epSn='B2', err=0), dict(epSn='A1', err=2)]:
            stream = Mock()
            stream.query.side_effect = [dict(epSn='A1', err=0), ack]
            with self.assertRaises(ValueError):
                transfer(stream, 'A1', 'mesh', bytes(100), Mock())
            self.assertEqual(stream.query.call_count, 2)
