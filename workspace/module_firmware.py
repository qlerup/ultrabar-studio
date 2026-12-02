"""UltraWorkSpace module OTA containers and acknowledged CoreBridge transfers."""
import hashlib
from hardware import CAN_PRODUCTS

MAX_FILE = 1024 * 1024
PACK_SIZE = {'can': 200, 'mesh': 32}


def inspect_image(image, module_type):
    if not 64 < len(image) <= MAX_FILE or image[:12] != b'UBX-OTA-FILE':
        raise ValueError('Choose an UltraBar module OTA .bin file (up to 1 MiB).')
    product = CAN_PRODUCTS.get(int.from_bytes(image[12:16], 'big'))
    if not product or product[0] != module_type:
        raise ValueError('The firmware product ID does not match the selected module.')
    if hashlib.md5(image[:36] + image[64:]).digest() != image[36:52]:
        raise ValueError('The firmware header checksum is invalid.')
    return dict(product=product[1], product_id=int.from_bytes(image[12:16], 'big'),
                version=image[16:32].split(b'\0', 1)[0].decode('utf-8', 'replace'),
                version_code=int.from_bytes(image[32:36], 'big'), size=len(image)-64)


def live_property(stream, serial, property_id):
    reply = stream.query(30200, dict(serialNo=serial, deviceId=0, propertyId=property_id), timeout=6)
    if (not isinstance(reply, dict) or reply.get('serialNo') != serial
            or reply.get('deviceId') != 0 or reply.get('propertyId') != property_id):
        raise ValueError('CoreBAR returned a property for a different module or property.')
    return reply.get('result')


def check_live_product(stream, serial, image):
    actual = live_property(stream, serial, 0)
    if type(actual) is not int or actual != int.from_bytes(image[12:16], 'big'):
        raise ValueError('The connected module product ID does not match the firmware. Flash blocked.')


def transfer(stream, serial, gateway, payload, progress):
    size = PACK_SIZE[gateway]
    def checked(action, fields, phase):
        reply = stream.query(action, dict(gatewayType=gateway, **fields), timeout=25)
        if not isinstance(reply, dict) or str(reply.get('epSn')).upper() != serial.upper():
            raise ValueError('Unexpected module acknowledgement during ' + phase + '.')
        if type(reply.get('err')) is not int or reply['err'] != 0:
            raise ValueError(f"{phase} failed (module error {reply.get('err')}).")

    checked(30400, dict(epSn=serial, fileSize=len(payload), packSize=size,
                        fileMD5=hashlib.md5(payload).hexdigest().upper()), 'OTA start')
    for number, offset in enumerate(range(0, len(payload), size)):
        chunk = payload[offset:offset+size]
        end = offset + len(chunk)
        checked(30401, dict(packNumber=number, isEndPack=end == len(payload),
                            data=chunk.hex().upper()), f'Packet {number + 1}')
        progress(end, len(payload))
