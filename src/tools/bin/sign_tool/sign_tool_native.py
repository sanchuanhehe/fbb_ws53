#!/usr/bin/env python3
# coding=utf-8
"""Native WS53 firmware image signing for the SDK's BrainpoolP256r1 format."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
import tempfile

# Matches secure_verify_boot.h and fota_format_st.py.
STRUCT_VERSION = 0x10000
ECC_ALGORITHM = 0x2A13C812
ROOT_AREA_SIZE = 0x80
KEY_AREA_SIZE = 0x100
CODE_INFO_SIZE = 0x200
COORDINATE_SIZE = 32
ECC_SIZE = 2 * COORDINATE_SIZE
FLASH_PLAINTEXT = 0x3C7896E1
KEY_AREA_SIGN_OFFSET = KEY_AREA_SIZE - ECC_SIZE
CODE_INFO_SIGN_OFFSET = CODE_INFO_SIZE - 2 * ECC_SIZE
# DER encoding of the RFC 5639 BrainpoolP256r1 OID.
BRAINPOOL_P256R1_OID = bytes.fromhex("06092b2403030208010107")


def load_config(path):
    config = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        name = name.strip()
        if sep and name and not name.startswith(("#", ";")):
            config[name] = value.strip().strip('"')
    return config


def openssl(*args, data=None):
    command = os.environ.get("WS53_OPENSSL", "openssl")
    proc = subprocess.run([command, *map(str, args)], input=data, capture_output=True)
    if proc.returncode != 0:
        # Some OpenSSL invocations carry sensitive arguments. Keep them out
        # of any exception or build log.
        raise ValueError("OpenSSL operation failed. Check the key format and OpenSSL installation.")
    return proc.stdout


def public_key(path):
    data = openssl("pkey", "-in", path, "-pubout", "-outform", "DER")
    if (BRAINPOOL_P256R1_OID not in data[:-ECC_SIZE]
            or data[-ECC_SIZE - 4:-ECC_SIZE] != b"\x03\x42\x00\x04"):
        raise ValueError("Expected an uncompressed BrainpoolP256r1 public key.")
    return data[-ECC_SIZE:]


def ecc_signature(key_path, data):
    der = openssl("dgst", "-sha256", "-sign", key_path, data=data)
    if not der or der[0] != 0x30 or len(der) < 8 or der[1] != len(der) - 2:
        raise ValueError("Invalid OpenSSL ECDSA signature.")
    values = []
    position = 2
    for _ in range(2):
        if position + 2 > len(der) or der[position] != 2:
            raise ValueError("Invalid ECDSA signature component.")
        length = der[position + 1]
        start = position + 2
        position = start + length
        if not 1 <= length <= COORDINATE_SIZE + 1 or position > len(der) or der[start] & 0x80:
            raise ValueError("Invalid ECDSA signature component length or sign.")
        values.append(int.from_bytes(der[start:position], "big").to_bytes(COORDINATE_SIZE, "big"))
    if position != len(der):
        raise ValueError("Trailing data in OpenSSL ECDSA signature.")
    return b"".join(values)


def sign_area(area, offset, config, key_name):
    if int(config["SignSuite"], 0) == 4:
        signature = sha256(area[:offset]).digest().ljust(ECC_SIZE, b"\0")
    else:
        signature = ecc_signature(config[key_name], bytes(area[:offset]))
    area[offset:offset + ECC_SIZE] = signature


def pack_root_key(config, source):
    image_id = int(config["ImageId"], 0)
    area = bytearray(ROOT_AREA_SIZE)
    struct.pack_into("<8I", area, 0, image_id, STRUCT_VERSION, ROOT_AREA_SIZE,
                     int(config["KeyOwnerId"], 0), int(config["KeyId"], 0),
                     ECC_ALGORITHM, ECC_ALGORITHM, ECC_SIZE)
    area[-ECC_SIZE:] = public_key(source)
    return bytes(area)


def pack_firmware(config, body):
    def number(key):
        return int(config[key], 0)

    suite = number("SignSuite")
    if suite not in (0, 4):
        raise ValueError("This firmware signing mode is not supported by the native tool.")
    if number("KeyAlg") != ECC_ALGORITHM or number("CompressFlag") != 0:
        raise ValueError("Expected an uncompressed WS53 BrainpoolP256r1 firmware image.")

    key = bytearray(KEY_AREA_SIZE)
    struct.pack_into("<13I", key, 0, number("ImageId"), STRUCT_VERSION, KEY_AREA_SIZE,
                     ECC_SIZE, number("KeyOwnerId"), number("KeyId"), ECC_ALGORITHM,
                     ECC_ALGORITHM, ECC_SIZE, number("KeyVersion"), number("KeyVersionMask"),
                     number("Msid"), number("MsidMask"))
    if suite != 4:
        public_key(config["RootKeyFile"])
        key[KEY_AREA_SIGN_OFFSET - ECC_SIZE:KEY_AREA_SIGN_OFFSET] = public_key(config["SubKeyFile"])
    sign_area(key, KEY_AREA_SIGN_OFFSET, config, "RootKeyFile")

    info = bytearray(CODE_INFO_SIZE)
    struct.pack_into("<10I", info, 0, number("CodeInfoImageId"), STRUCT_VERSION,
                     CODE_INFO_SIZE, ECC_SIZE, number("Version"), number("VersionMask"),
                     number("Msid"), number("MsidMask"), 0, len(body))
    info[0x28:0x48] = sha256(body).digest()
    struct.pack_into("<I", info, 0x48, FLASH_PLAINTEXT)
    struct.pack_into("<II", info, 0x80, len(body), number("TextSegmentSize"))
    if config.get("Iv"):
        if suite != 4:
            raise ValueError("This WS53 tool supports IV metadata only for the SDK digest profile.")
        salt1, salt2, iv = (bytes.fromhex(config[k]) for k in ("ProtectionKeyL1", "ProtectionKeyL2", "Iv"))
        if len(salt1) != 16 or len(salt2) not in (12, 16) or len(iv) != 16:
            raise ValueError("Invalid WS53 code-info metadata lengths.")
        struct.pack_into("<I", info, 0x48, 0x1E6987C3)
        info[0x4C:0x7C] = salt1 + salt2.ljust(16, b"\0") + iv
    sign_area(info, CODE_INFO_SIGN_OFFSET, config, "SubKeyFile")
    return key + info + body


def write_output(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        temp_path = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp_path.replace(path)
        finally:
            if temp_path.exists():
                temp_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("0", "1"))
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        if config.get("RootKeyFileExt") or config.get("SubKeyFileExt"):
            raise ValueError("Extended key profiles are not supported.")
        source, destination = Path(config["SrcFile"]), Path(config["DstFile"])
        if args.mode == "1":
            image = pack_root_key(config, source)
            write_output(destination, image)
            write_output(Path(str(destination) + ".hash"), sha256(image).hexdigest().upper().encode())
        else:
            write_output(destination, pack_firmware(config, source.read_bytes()))
    except (KeyError, OSError, ValueError, OverflowError, struct.error) as exc:
        parser.exit(1, f"Native WS53 signer: {exc}\n")


if __name__ == "__main__":
    main()
