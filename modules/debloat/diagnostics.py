"""Read the effective Windows diagnostic level through the Windows Runtime API."""
import ctypes
from uuid import UUID


def collection_level():
    # Windows.System.Profile.IPlatformDiagnosticsAndUsageDataSettingsStatics.
    # IInspectable contributes six slots; CollectionLevel is the first property.
    name = "Windows.System.Profile.PlatformDiagnosticsAndUsageDataSettings"
    iid = UUID("b6e24c1b-7b1c-4b32-8c62-a66597ce723a").bytes_le
    ptr = ctypes.c_void_p
    try:
        api = ctypes.OleDLL("combase")
        api.RoInitialize(0)
        try:
            handle = ptr()
            api.WindowsCreateString(ctypes.c_wchar_p(name), len(name), ctypes.byref(handle))
            try:
                factory = ptr()
                api.RoGetActivationFactory(handle, ctypes.byref(ctypes.create_string_buffer(iid)), ctypes.byref(factory))
                table = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ptr))).contents
                try:
                    level = ctypes.c_int()
                    getter = ctypes.WINFUNCTYPE(ctypes.c_long, ptr, ctypes.POINTER(ctypes.c_int))(table[6])
                    return level.value if getter(factory, ctypes.byref(level)) == 0 else None
                finally:
                    ctypes.WINFUNCTYPE(ctypes.c_ulong, ptr)(table[2])(factory)
            finally:
                api.WindowsDeleteString(handle)
        finally:
            ctypes.windll.combase.RoUninitialize()
    except (OSError, AttributeError):
        return None
