"""Read ACIS (SAB) solid data from DWG 2013+ files (AC1027 / AC1032).

Since AutoCAD 2013 the ACIS data of 3DSOLID / REGION / BODY / SURFACE entities is
no longer stored in the entity itself but in a separate section of the DWG file
named ``AcDb:AcDsPrototype_1b``.  LibreDWG (0.13) parses only the headers of
this section, so ``dwg2dxf`` writes these entities with empty ACIS data.

This module reads that section directly from the DWG file:

* decrypts the R2004-style file header,
* reads the page map and the section map (LZ77 compressed system pages),
* assembles and decompresses the data pages of ``AcDsPrototype_1b``,
* and walks the AcDs "_data_" segments to map entity handles to SAB blobs.

The result can be passed to ``ezdxf.acis.api.load()``.
"""
from __future__ import annotations

import struct

__all__ = ["read_acds_sab", "DwgFormatError"]

SAB_SIGNATURES = (b"ACIS BinaryFile", b"ASM BinaryFile4")
ACDS_SECTION = "AcDb:AcDsPrototype_1b"


class DwgFormatError(Exception):
    pass


# --------------------------------------------------------------------------
# R2004 LZ77 decompression (port of LibreDWG decompress_R2004_section)
# --------------------------------------------------------------------------
class _Reader:
    __slots__ = ("buf", "pos", "end")

    def __init__(self, buf: bytes, pos: int, end: int):
        self.buf, self.pos, self.end = buf, pos, end

    def byte(self) -> int:
        if self.pos >= len(self.buf):
            raise DwgFormatError("unexpected end of compressed data")
        b = self.buf[self.pos]
        self.pos += 1
        return b


def _literal_length(r: _Reader) -> tuple[int, int]:
    """Returns (literal length, opcode)."""
    b = r.byte()
    if 0x01 <= b <= 0x0F:
        return b + 3, 0
    if b == 0:
        total = 0x0F
        while True:
            b = r.byte()
            if b != 0:
                break
            total += 0xFF
        return total + b + 3, 0
    return 0, b  # b & 0xF0 -> opcode


def _long_offset(r: _Reader) -> int:
    total = 0
    b = r.byte()
    if b == 0:
        total = 0xFF
        while True:
            b = r.byte()
            if b != 0:
                break
            total += 0xFF
    return total + b


def _two_byte_offset(r: _Reader) -> tuple[int, int]:
    b1 = r.byte()
    b2 = r.byte()
    return (b1 >> 2) | (b2 << 6), b1 & 0x03


def decompress_r2004(buf: bytes, pos: int, comp_size: int, decomp_size: int) -> bytes:
    r = _Reader(buf, pos, pos + comp_size)
    dst = bytearray()
    lit, opcode = _literal_length(r)
    dst += buf[r.pos:r.pos + lit]
    r.pos += lit
    while r.pos < r.end and len(dst) < decomp_size:
        if opcode == 0:
            opcode = r.byte()
        if opcode >= 0x40:
            comp_bytes = ((opcode & 0xF0) >> 4) - 1
            op2 = r.byte()
            comp_offset = (op2 << 2) | ((opcode & 0x0C) >> 2)
            if opcode & 0x03:
                lit = opcode & 0x03
                opcode = 0
            else:
                lit, opcode = _literal_length(r)
        elif 0x21 <= opcode <= 0x3F:
            comp_bytes = opcode - 0x1E
            comp_offset, lit = _two_byte_offset(r)
            if lit:
                opcode = 0
            else:
                lit, opcode = _literal_length(r)
        elif opcode == 0x20:
            comp_bytes = _long_offset(r) + 0x21
            comp_offset, lit = _two_byte_offset(r)
            if lit:
                opcode = 0
            else:
                lit, opcode = _literal_length(r)
        elif 0x12 <= opcode <= 0x1F:
            comp_bytes = (opcode & 0x0F) + 2
            comp_offset, lit = _two_byte_offset(r)
            comp_offset += 0x3FFF
            if lit:
                opcode = 0
            else:
                lit, opcode = _literal_length(r)
        elif opcode == 0x10:
            comp_bytes = _long_offset(r) + 9
            comp_offset, lit = _two_byte_offset(r)
            comp_offset += 0x3FFF
            if lit:
                opcode = 0
            else:
                lit, opcode = _literal_length(r)
        elif opcode == 0x11:
            break
        else:
            raise DwgFormatError(f"invalid LZ77 opcode 0x{opcode:02x}")

        src = len(dst) - comp_offset - 1
        if src < 0:
            raise DwgFormatError("invalid LZ77 back reference")
        if comp_offset + 1 >= comp_bytes:
            dst += dst[src:src + comp_bytes]
        else:  # overlapping copy
            for i in range(comp_bytes):
                dst.append(dst[src + i])
        if lit:
            dst += buf[r.pos:r.pos + lit]
            r.pos += lit
    if len(dst) < decomp_size:
        dst += bytes(decomp_size - len(dst))
    return bytes(dst[:decomp_size])


# --------------------------------------------------------------------------
# R2004+ file structure
# --------------------------------------------------------------------------
def _decrypt_header(data: bytes) -> bytes:
    out = bytearray(len(data))
    seed = 1
    for i, b in enumerate(data):
        seed = (seed * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        out[i] = b ^ ((seed >> 16) & 0xFF)
    return bytes(out)


def _read_system_page(buf: bytes, address: int, expected_type: int) -> bytes:
    page_type, decomp_size, comp_size, comp_type, _crc = struct.unpack_from(
        "<5I", buf, address
    )
    if page_type != expected_type:
        raise DwgFormatError(f"unexpected system page type 0x{page_type:08x}")
    if comp_type == 2:
        return decompress_r2004(buf, address + 20, comp_size, decomp_size)
    return buf[address + 20:address + 20 + decomp_size]


def read_section(buf: bytes, name: str) -> bytes | None:
    """Return the decompressed content of a named section of an R2004+ DWG."""
    version = buf[:6].decode("ascii", "replace")
    if version not in ("AC1018", "AC1024", "AC1027", "AC1032"):
        raise DwgFormatError(f"unsupported DWG version for section reading: {version}")
    hdr = _decrypt_header(buf[0x80:0x80 + 0x6C])
    if not hdr.startswith(b"AcFssFcAJMB"):
        raise DwgFormatError("invalid R2004 file header")
    page_map_address = struct.unpack_from("<Q", hdr, 0x54)[0] + 0x100
    section_map_id = struct.unpack_from("<I", hdr, 0x5C)[0]

    # page map: (number, size) pairs, gaps carry 4 more fields
    page_map = _read_system_page(buf, page_map_address, 0x41630E3B)
    pages: dict[int, int] = {}
    address = 0x100
    pos = 0
    while pos + 8 <= len(page_map):
        number, size = struct.unpack_from("<iI", page_map, pos)
        pos += 8
        if number >= 0:
            pages[number] = address
        else:
            pos += 16
        address += size

    if section_map_id not in pages:
        raise DwgFormatError("section map page not found")
    smap = _read_system_page(buf, pages[section_map_id], 0x4163003B)
    num_desc = struct.unpack_from("<I", smap, 0)[0]
    pos = 20
    for _ in range(num_desc):
        if pos + 96 > len(smap):
            break
        (size, num_pages, max_decomp, _unk, compressed, _sec_id, _encrypted) = (
            struct.unpack_from("<Q6I", smap, pos)
        )
        sec_name = smap[pos + 32:pos + 96].split(b"\0", 1)[0].decode("ascii", "replace")
        pos += 96
        page_list = []
        for _j in range(num_pages):
            pnum, psize, poffset = struct.unpack_from("<iIQ", smap, pos)
            page_list.append((pnum, psize, poffset))
            pos += 16
        if sec_name != name:
            continue
        out = bytearray(size)
        for pnum, _psize, poffset in page_list:
            addr = pages.get(pnum)
            if addr is None:
                continue
            mask = 0x4164536B ^ (addr & 0xFFFFFFFF)
            fields = [v ^ mask for v in struct.unpack_from("<8I", buf, addr)]
            tag, data_size = fields[0], fields[2]
            start = fields[4] | (fields[5] << 32)
            if tag != 0x4163043B:
                raise DwgFormatError("invalid data page tag")
            if compressed == 2:
                chunk = decompress_r2004(buf, addr + 32, data_size, max_decomp)
            else:
                chunk = buf[addr + 32:addr + 32 + data_size]
            offset = start if start else poffset
            end = min(offset + len(chunk), size)
            out[offset:end] = chunk[:end - offset]
        return bytes(out)
    return None


# --------------------------------------------------------------------------
# AcDs datastorage
# --------------------------------------------------------------------------
def _parse_acds(data: bytes) -> dict[int, bytes]:
    """Map entity handle -> SAB bytes."""
    if len(data) < 56 or data[:4] != b"jard":
        raise DwgFormatError("invalid AcDs datastorage header")
    (segidx_offset, _u, num_segidx) = struct.unpack_from("<III", data, 24)
    datidx_segidx = struct.unpack_from("<I", data, 40)[0]
    segidx = []
    for i in range(num_segidx):
        off, size = struct.unpack_from("<QI", data, segidx_offset + 48 + i * 12)
        segidx.append((off, size))

    def seg_header(i):
        off = segidx[i][0]
        sig = struct.unpack_from("<H", data, off)[0]
        name = data[off + 2:off + 8]
        return off, sig, name

    result: dict[int, bytes] = {}
    # datidx: list of (segidx, offset, schidx) of data records
    off, sig, name = seg_header(datidx_segidx)
    if name != b"datidx":
        raise DwgFormatError("AcDs datidx segment not found")
    num_entries = struct.unpack_from("<I", data, off + 48)[0]
    entries = [
        struct.unpack_from("<III", data, off + 56 + k * 12) for k in range(num_entries)
    ]
    # A "_data_" segment starts with a table of 20 byte record headers
    # (RL header size, RL unknown, RLL entity handle, RL data offset), followed
    # by the data area; each data item is "RL size" + payload.
    per_segment: dict[int, int] = {}
    for seg, _rec_off, _schidx in entries:
        per_segment[seg] = per_segment.get(seg, 0) + 1
    for seg, rec_off, _schidx in entries:
        if seg >= len(segidx):
            continue
        soff, _ssig, sname = seg_header(seg)
        if sname != b"_data_":
            continue
        base = soff + 48  # after the segment header
        hdr_size, _unk, handle, local = struct.unpack_from("<IIQI", data, base + rec_off)
        data_area = base + per_segment[seg] * (hdr_size or 20)
        pos = data_area + local
        if pos + 4 > len(data):
            continue
        size = struct.unpack_from("<I", data, pos)[0]
        payload = data[pos + 4:pos + 4 + size]
        blob = _extract_blob(data, payload, segidx)
        if blob:
            result[handle] = blob
    return result


def _extract_blob(data: bytes, payload: bytes, segidx) -> bytes | None:
    """The record payload is either the SAB itself or a reference to blob01 pages."""
    for sig in SAB_SIGNATURES:
        k = payload.find(sig)
        if k >= 0:
            return _trim_sab(payload[k:])
    # blob reference: RLL total size, RL num pages, RL record size, RL page size,
    # RL last page size, RL unknown1, RL unknown2, then pages (RL segidx, RL size)
    if len(payload) >= 32:
        total, npages = struct.unpack_from("<QI", payload, 0)
        if 0 < npages < 100000 and len(payload) >= 32 + npages * 8:
            out = bytearray()
            for k in range(npages):
                seg, size = struct.unpack_from("<II", payload, 32 + k * 8)
                if seg >= len(segidx):
                    return None
                soff = segidx[seg][0]
                if data[soff + 2:soff + 8] != b"blob01":
                    return None
                # blob01 header: 48 bytes segment header + RLL total + RLL offset
                # + RL page count + RL page index + RL page size + RL unk
                dstart = soff + 48 + 32
                out += data[dstart:dstart + size]
            for sig in SAB_SIGNATURES:
                k = out.find(sig)
                if k >= 0:
                    return _trim_sab(bytes(out[k:]))
    return None


def _trim_sab(sab: bytes) -> bytes:
    """Cut trailing bytes after the SAB terminator token sequence."""
    for end in (b"\x0e\x03End\x0e\x02of\x0e\x03ASM\x0d\x04data",
                b"\x0e\x03End\x0e\x02of\x0e\x04ACIS\x0d\x04data"):
        k = sab.rfind(end)
        if k >= 0:
            return sab[:k + len(end)]
    return sab


def read_acds_sab(path: str) -> dict[int, bytes]:
    """Returns {entity handle (int): SAB data} for a DWG 2013+ file.

    Returns an empty dict for DWG files without an AcDs section.
    """
    with open(path, "rb") as f:
        buf = f.read()
    if buf[:6] not in (b"AC1027", b"AC1032"):
        return {}
    data = read_section(buf, ACDS_SECTION)
    if not data:
        return {}
    return _parse_acds(data)
