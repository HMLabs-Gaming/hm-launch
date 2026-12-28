"""Inspect icon resources without running the installer, and read the smoke-test HWND."""
import ctypes as ct
import struct
from ctypes import wintypes as wt

from icons import SIZES, pixels
from prepare import require

user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
gdi = ct.WinDLL("gdi32", use_last_error=True)
pointer = ct.c_void_p


def api(library, name, result, *args):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = args
    return function


def resources(exe):
    load = api(kernel, "LoadLibraryExW", pointer, wt.LPCWSTR, pointer, wt.DWORD)
    free = api(kernel, "FreeLibrary", wt.BOOL, pointer)
    find = api(kernel, "FindResourceW", pointer, pointer, pointer, pointer)
    size = api(kernel, "SizeofResource", wt.DWORD, pointer, pointer)
    resource = api(kernel, "LoadResource", pointer, pointer, pointer)
    lock = api(kernel, "LockResource", pointer, pointer)
    handle = load(str(exe.resolve()), None, 2)
    require(handle, f"Cannot read {exe}")

    def read(name, kind):
        ref = find(handle, name, kind)
        require(ref, f"Missing resource {name}/{kind} in {exe}")
        data = lock(resource(handle, ref))
        require(data, "Cannot read resource")
        return ct.string_at(data, size(handle, ref))

    try:
        groups = []
        callback_type = ct.WINFUNCTYPE(wt.BOOL, pointer, pointer, pointer, pointer)

        @callback_type
        def collect(_, __, name, ___):
            groups.append(name if name <= 65535 else ct.wstring_at(name))
            return True

        enum = api(kernel, "EnumResourceNamesW", wt.BOOL, pointer, pointer, callback_type, pointer)
        require(enum(handle, 14, collect, None) and groups, "Missing icon group")
        group = read(groups[0], 14)
        count = struct.unpack_from("<H", group, 4)[0]
        images = {}
        for i in range(count):
            width, height, _, _, _, _, length, name = struct.unpack_from("<BBBBHHIH", group, 6 + i * 14)
            image = read(name, 3)
            require(len(image) == length and width == height, "Invalid icon resource")
            images[width or 256] = image
        return images
    finally:
        free(handle)


def verify_resources(exe, expected):
    images = resources(exe)
    require(set(images) == set(SIZES), f"Wrong icon sizes: {exe.name}")
    for size, data in images.items():
        require(data == expected[size], f"Wrong {size}px icon resource in {exe.name}")
    print(f"{exe.name}: all {len(images)} icon resources match the supplied ICO")


class IconInfo(ct.Structure):
    _fields_ = [("icon", wt.BOOL), ("x", wt.DWORD), ("y", wt.DWORD), ("mask", pointer), ("color", pointer)]


class Bitmap(ct.Structure):
    _fields_ = [("type", wt.LONG), ("width", wt.LONG), ("height", wt.LONG), ("stride", wt.LONG),
                ("planes", wt.WORD), ("bits", wt.WORD), ("data", pointer)]


def window_icon(window, ico, kind):
    send = api(user, "SendMessageW", pointer, pointer, wt.UINT, wt.WPARAM, wt.LPARAM)
    get = api(user, "GetIconInfo", wt.BOOL, pointer, ct.POINTER(IconInfo))
    bitmap = api(gdi, "GetObjectW", ct.c_int, pointer, ct.c_int, pointer)
    delete = api(gdi, "DeleteObject", wt.BOOL, pointer)
    dc = api(user, "GetDC", pointer, pointer)
    release = api(user, "ReleaseDC", ct.c_int, pointer, pointer)
    dib = api(gdi, "GetDIBits", ct.c_int, pointer, pointer, wt.UINT, wt.UINT, pointer, pointer, wt.UINT)
    name = ("ICON_SMALL", "ICON_BIG")[kind]
    icon = send(window, 0x7f, kind, 0)
    require(icon, f"No WM_GETICON {name}")
    info = IconInfo()
    require(get(icon, ct.byref(info)), "GetIconInfo failed")
    try:
        bm = Bitmap()
        require(bitmap(info.color, ct.sizeof(bm), ct.byref(bm)), "GetObjectW failed")
        size = bm.width
        require(size == bm.height and size in SIZES, f"Unexpected {name} size: {size}")
        header = ct.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, size, -size, 1, 32, 0, 0, 0, 0, 0, 0))
        data = ct.create_string_buffer(size * size * 4)
        context = dc(None)
        try:
            require(dib(context, info.color, 0, size, data, header, 0) == size, "Cannot read icon pixels")
        finally:
            release(None, context)
        length, start = struct.unpack_from("<II", ico, 14 + 16 * SIZES.index(size))
        rgba = b"".join(pixels(ico[start:start+length], size))
        require(data.raw[3::4] == rgba[3::4], "Window icon alpha does not match the HMLabs symbol")
        require(all(data.raw[i:i+3] == rgba[i:i+3][::-1] for i in range(0, len(rgba), 4) if rgba[i+3] == 255),
                "Window icon colors do not match the HMLabs symbol")
        print(f"WM_GETICON {name}: {size}px, matching alpha and opaque colors")
    finally:
        delete(info.mask)
        delete(info.color)
