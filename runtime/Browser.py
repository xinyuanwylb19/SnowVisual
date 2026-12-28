# Created on Dec 27, 2026, Author: Xinyuan Wei.
# What the calculation files of SnowVisual need in a browser and do not find there: GeoTIFF files with deflate compression, downloads, and models of a newer XGBoost.
# prepare() puts these parts in the place of the parts of the desktop app, so that SWE_Model.py, Data_Files.py and Online_Data.py stay as they are.
import datetime
import io
import json
import os
import struct
import time
import urllib.error
import zlib
import numpy as np
import rasterio
import Online_Data
import Shared

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# Numbers of the tags of a TIFF file that change when it is unpacked, and the bytes of one value of each type of tag.
Tags = {"Kind": 254, "Width": 256, "Height": 257, "Bits": 258, "Compression": 259, "Samples": 277, "Rows": 278, "Planar": 284, "Predictor": 317, "Tile_Width": 322, "Tile_Height": 323, "Format": 339}
Strip_Tags, Tile_Tags, Child_Tag = (273, 279), (324, 325), 330
Type_Sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
Type_Letters = {1: "B", 3: "H", 4: "I", 13: "I", 16: "Q", 18: "Q"}
# The compressions that the GDAL of the browser reads by itself, those that are unpacked here, and the names of the others for the message.
Plain_Kinds = [1, 5, 32773]
Deflate_Kinds = [8, 32946]
Other_Kinds = {6: "JPEG", 7: "JPEG", 34887: "LERC", 34925: "LZMA", 50000: "ZSTD", 50001: "WebP", 50002: "JPEG XL"}
# The folder of the unpacked files. Each is taken away as soon as it is open, so that its memory is free when it is closed.
Plain_Folder = "/work/plain"
# The address of the elevation tiles for web pages. It is the public copy of Copernicus GLO-30 on the Microsoft Planetary Computer. The copy of the desktop app does not answer web pages.
# Everyone may read this copy, with a short key that Microsoft gives without an account. A key holds for some minutes, and a new one is asked for so many seconds before its end.
Dem_Address = "https://elevationeuwest.blob.core.windows.net/copernicus-dem/COP30_hh/{0}.tif"
Dem_Host = "https://elevationeuwest.blob.core.windows.net/"
Key_Address = "https://planetarycomputer.microsoft.com/api/sas/v1/token/elevationeuwest/copernicus-dem"
Key_Slack = 120

# -----------------------------------------------------------------------------
# GeoTIFF files.
# -----------------------------------------------------------------------------
# The GDAL of the browser has no deflate compression, which the maps of SnowVisual and many elevation files have. Such a file is unpacked in the memory before it is opened. Every value stays as it is.
# The tags of each picture of a TIFF file, with their type and bytes. Tiff is None for a file of another kind, which rasterio then judges by itself.
class Tiff:
    def __init__(self, content):
        self.content = content
        self.order = {b"II": "<", b"MM": ">"}.get(content[:2])
        kind = struct.unpack(self.order + "H", content[2:4])[0] if self.order and len(content) >= 8 else 0
        if kind not in [42, 43]:
            raise ValueError("no TIFF file")
        # The offsets of a large TIFF file (BigTIFF) have eight bytes, and those of other files four.
        self.big, self.pictures, seen = kind == 43, [], set()
        place = struct.unpack(self.order + ("Q" if self.big else "I"), content[8:16] if self.big else content[4:8])[0]
        while place and place not in seen:
            seen.add(place)
            tags, place = self.read_tags(place)
            self.pictures.append(tags)
    def read_tags(self, place):
        head, entry, inline = (8, 20, 8) if self.big else (2, 12, 4)
        number = struct.unpack(self.order + ("Q" if self.big else "H"), self.content[place:place + head])[0]
        tags = {}
        for k in range(number):
            start = place + head + k * entry
            tag, kind, count = struct.unpack(self.order + ("HHQ" if self.big else "HHI"), self.content[start:start + entry - inline])
            size = Type_Sizes.get(kind, 1) * count
            value = self.content[start + entry - inline:start + entry]
            if size > inline:
                offset = struct.unpack(self.order + ("Q" if self.big else "I"), value)[0]
                value = self.content[offset:offset + size]
            tags[tag] = (kind, count, bytes(value[:size]))
        end = place + head + number * entry
        return tags, struct.unpack(self.order + ("Q" if self.big else "I"), self.content[end:end + (8 if self.big else 4)])[0]
    # The whole numbers of a tag as an array, or the given numbers when the picture has no such tag.
    def numbers(self, tags, tag, default = None):
        if tag not in tags:
            return default
        kind, count, value = tags[tag]
        return np.frombuffer(value, self.order + Type_Letters[kind], count).astype(np.int64)
    def number(self, tags, name, default):
        return int(self.numbers(tags, Tags[name], [default])[0])
# Take back the predictor of a block: the values were kept as differences from their neighbors on the left. Predictor 3 also split the bytes of decimal numbers into groups.
def undo_predictor(data, predictor, rows, samples, bits, order):
    size, line = bits // 8, len(data) // rows
    if predictor == 2 and size in [1, 2, 4, 8]:
        values = np.frombuffer(data, f"{order}u{size}").reshape(rows, -1, samples)
        return np.cumsum(values, axis = 1, dtype = f"u{size}").astype(f"{order}u{size}").tobytes()
    if predictor == 3 and size in [2, 4, 8]:
        digits = np.cumsum(np.frombuffer(data, "u1").reshape(rows, line // samples, samples), axis = 1, dtype = "u1").reshape(rows, size, line // size)
        # The first group has the first byte of each number, which is that of the largest digits.
        return np.ascontiguousarray(digits.transpose(0, 2, 1)).view(f">f{size}").astype(f"{order}f{size}").tobytes()
    raise ValueError("unknown predictor")
# A TIFF file without compression, from one with deflate compression. The smaller copies of the picture for fast drawing are left out. Blocks that are the same, such as those without any ice, are written once.
def unpack(tiff):
    order, parts, place, pictures = tiff.order, [b"\0" * 16], 16, []
    for number, tags in enumerate(tiff.pictures):
        if number and tiff.number(tags, "Kind", 0) & 1:
            continue
        tags = dict(tags)
        if tiff.number(tags, "Compression", 1) in Deflate_Kinds:
            width, height, samples = tiff.number(tags, "Width", 0), tiff.number(tags, "Height", 0), tiff.number(tags, "Samples", 1)
            bits, predictor, planar = tiff.number(tags, "Bits", 1), tiff.number(tags, "Predictor", 1), tiff.number(tags, "Planar", 1) == 2
            tiled = Tile_Tags[0] in tags
            offset_tag, count_tag = Tile_Tags if tiled else Strip_Tags
            offsets, counts = tiff.numbers(tags, offset_tag), tiff.numbers(tags, count_tag)
            rows = tiff.number(tags, "Tile_Height", 0) if tiled else min(tiff.number(tags, "Rows", height), height)
            strips, inside = -(-height // rows), 1 if planar else samples
            new_offsets, new_counts, known = np.zeros(len(offsets), dtype = np.int64), np.zeros(len(offsets), dtype = np.int64), {}
            for k, (offset, count) in enumerate(zip(offsets.tolist(), counts.tolist())):
                # A block without bytes has no data, which GDAL knows.
                if not count:
                    continue
                lines = rows if tiled else min(rows, height - (k % strips) * rows)
                packed = tiff.content[offset:offset + count]
                key = (bytes(packed), lines)
                if key not in known:
                    data = zlib.decompress(packed)
                    if predictor > 1:
                        data = undo_predictor(data, predictor, lines, inside, bits, order)
                    known[key] = (place, len(data))
                    parts.append(data + b"\0" * (-len(data) % 8))
                    place += len(parts[-1])
                new_offsets[k], new_counts[k] = known[key]
            tags[Tags["Compression"]] = (3, 1, struct.pack(order + "H", 1))
            tags[offset_tag] = (16, len(offsets), new_offsets.astype(order + "u8").tobytes())
            tags[count_tag] = (16, len(offsets), new_counts.astype(order + "u8").tobytes())
            tags.pop(Tags["Predictor"], None)
        else:
            # A picture with another compression, such as a mask, keeps its blocks.
            offset_tag, count_tag = Tile_Tags if Tile_Tags[0] in tags else Strip_Tags
            offsets, counts = tiff.numbers(tags, offset_tag), tiff.numbers(tags, count_tag)
            moved = []
            for offset, count in zip(offsets.tolist(), counts.tolist()):
                moved.append(place if count else 0)
                if count:
                    parts.append(bytes(tiff.content[offset:offset + count]) + b"\0" * (-count % 8))
                    place += len(parts[-1])
            tags[offset_tag] = (16, len(offsets), np.array(moved, dtype = order + "u8").tobytes())
        tags.pop(Child_Tag, None)
        pictures.append(tags)
    # The lists of the tags stand after the blocks, each with the place of the next one.
    parts[0] = (b"II" if order == "<" else b"MM") + struct.pack(order + "HHHQ", 43, 8, 0, place)
    for number, tags in enumerate(pictures):
        entries, extra, start = b"", b"", place + 8 + 20 * len(tags) + 8
        for tag in sorted(tags):
            kind, count, value = tags[tag]
            if len(value) > 8:
                field = struct.pack(order + "Q", start + len(extra))
                extra += value + b"\0" * (-len(value) % 8)
            else:
                field = value.ljust(8, b"\0")
            entries += struct.pack(order + "HHQ", tag, kind, count) + field
        place = start + len(extra)
        parts.append(struct.pack(order + "Q", len(tags)) + entries + struct.pack(order + "Q", place if number < len(pictures) - 1 else 0) + extra)
    return parts
# Open a GeoTIFF file as rasterio does. A deflated file is unpacked first, and a file with a compression that the browser cannot read is refused with a sentence.
# New files get LZW compression in place of deflate, which is without loss as well, and which every GIS program and the desktop app read.
Open_File = rasterio.open
def open_file(file, mode = "r", **options):
    if mode != "r":
        if str(options.get("compress", "")).lower() == "deflate":
            options["compress"] = "lzw"
        return Open_File(file, mode, **options)
    try:
        with open(file, "rb") as source:
            head = source.read(4)
            tiff = Tiff(memoryview(head + source.read())) if head in [b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"] else None
        kind = tiff.number(tiff.pictures[0], "Compression", 1) if tiff else 1
    except (OSError, ValueError, KeyError, IndexError, struct.error):
        return Open_File(file, mode, **options)
    if kind in Plain_Kinds:
        return Open_File(file, mode, **options)
    if kind not in Deflate_Kinds:
        raise Shared.Data_Error(f"{os.path.basename(file)} has {Other_Kinds.get(kind, 'a rare')} compression, which the web version cannot read. Save the file with deflate or LZW compression, or without compression.")
    try:
        parts = unpack(tiff)
    except (zlib.error, ValueError, KeyError, IndexError, struct.error):
        raise rasterio.errors.RasterioIOError(f"{file} could not be unpacked.")
    os.makedirs(Plain_Folder, exist_ok = True)
    plain = os.path.join(Plain_Folder, os.path.basename(file))
    with open(plain, "wb") as target:
        for part in parts:
            target.write(part)
    del parts, tiff
    try:
        return Open_File(plain, mode, **options)
    finally:
        os.remove(plain)

# -----------------------------------------------------------------------------
# Downloads.
# -----------------------------------------------------------------------------
# The answer of a server, with the parts of an answer of urllib that Online_Data uses.
class Reply:
    def __init__(self, request):
        self.status = int(request.status)
        self.headers = {name: request.getResponseHeader(name) for name in ["Content-Length", "Content-Type"]}
        self.content = io.BytesIO(request.response.to_py() if request.response else b"")
    def read(self, size = None):
        return self.content.read() if size is None else self.content.read(size)
    def close(self):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *error):
        pass
# The address of an elevation tile with the key for it. Any other address stays as it is.
Key = {"Text": "", "End": 0}
def sign(address):
    if not address.startswith(Dem_Host):
        return address
    if time.time() > Key["End"] - Key_Slack:
        reply = json.loads(open_url(Key_Address).read())
        Key["Text"], Key["End"] = reply["token"], datetime.datetime.fromisoformat(reply["msft:expiry"].replace("Z", "+00:00")).timestamp()
    return f"{address}?{Key['Text']}"
# Ask a server through the browser, and wait for its answer. The browser does not say why there is no answer.
def open_url(address, headers = None, method = "GET", seconds = Online_Data.Timeout):
    from js import XMLHttpRequest
    from pyodide.ffi import JsException
    request = XMLHttpRequest.new()
    try:
        request.open(method, sign(address), False)
        request.responseType = "arraybuffer"
        request.timeout = seconds * 1000
        for name, value in (headers or {}).items():
            request.setRequestHeader(name, value)
        request.send(None)
    except JsException:
        raise urllib.error.URLError("no answer")
    if request.status >= 400:
        raise urllib.error.HTTPError(address, int(request.status), str(request.statusText), {}, Reply(request).content)
    return Reply(request)
# Whether the browser says that there is internet.
def internet():
    from js import navigator
    return bool(navigator.onLine)

# -----------------------------------------------------------------------------
# Models.
# -----------------------------------------------------------------------------
# XGBoost 3 writes the mean SWE of a model as a list with one number, which the XGBoost of the browser does not read. The number is taken out of the list. The trees are the same in both.
def convert_model(file):
    with open(file, encoding = "utf-8") as source:
        model = json.load(source)
    try:
        values = model["learner"]["learner_model_param"]
        if values["base_score"].startswith("["):
            values["base_score"] = values["base_score"].strip("[]").split(",")[0]
            with open(file, "w", encoding = "utf-8") as target:
                json.dump(model, target)
    except (KeyError, TypeError, AttributeError):
        pass

# -----------------------------------------------------------------------------
# Start.
# -----------------------------------------------------------------------------
def prepare():
    rasterio.open = open_file
    Online_Data.open_url, Online_Data.internet, Online_Data.Dem_Address = open_url, internet, Dem_Address
