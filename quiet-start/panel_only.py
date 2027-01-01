"""Add minimal, default-off panel display guards to the three UEFI sources."""

_NL = chr(10)
_BSL = chr(92)
FLAG_DECL = "STATIC volatile BOOLEAN mShengShowPanelInfo = FALSE;"

_DARWIN_DECL_ANCHOR = "STATIC EFI_HANDLE  mImage;" + _NL

_DARWIN_NORMAL_PRINT_ANCHORS = (
    'Print (L"DARWINBOOT: window auto 0x%lx (config',
    'Print (L"DARWINBOOT: ARM64 va=0x%lx pa=0x%lx args=0x%lx entry=0x%lx owned=0x%lx',
    'Print (L"DARWINBOOT: payload disk 0x%lx + 0x%lx type %d state %x usable 0x%lx',
    'Print (L"DARWINBOOT: initrd buffer 0x%lx + 0x%lx type %d state %x usable 0x%lx',
    'Print (L"DARWINBOOT: free memory outside the window: %lu ranges of %lu, 0x%lx bytes',
    'Print (L"DARWINBOOT: dxe-hole 0x%lx + 0x%lx type=%u',
    'Print (L"DARWINBOOT: outside 0x%lx + 0x%lx',
    'Print (L"DARWINBOOT: window head=0x%lx usable=0x%lx excluded ranges=%lu of %lu',
    'Print (L"DARWINBOOT: excluded 0x%lx + 0x%lx',
    'Print (L"DARWINBOOT: video base=0x%lx display=%lu row=%lu width=%lu height=%lu depth=%lu',
    'Print (L"DARWINBOOT: command line: %a',
    'Print (L"DARWINBOOT: inputs validated; exiting boot services',
    'Print (L"DARWINBOOT: loader v2 installed EL%u',
)

_FRAMEBUFFER_ANCHOR = _NL.join((
    "UINTN",
    "EFIAPI",
    "SerialPortWrite (",
    "  IN UINT8 *Buffer,",
    "  IN UINTN  NumberOfBytes)",
    "{",
    "  EFI_STATUS           Status;",
    "  EFI_PHYSICAL_ADDRESS FbBase;",
    "  UINT64               FbLength;",
)) + _NL

_FRAMEBUFFER_GUARD = _NL.join((
    "  STATIC volatile BOOLEAN mShengShowPanelInfo = FALSE;",
    "",
    "  if (!mShengShowPanelInfo) {",
    "    return NumberOfBytes;",
    "  }",
)) + _NL

_GOP_DECL_ANCHOR = "STATIC VOID  *mRegistration;" + _NL

_GOP_MARKER_CALL_ANCHORS = (
    "PaintBltMarker (Gop);",
    "PaintLinearMarker (Handoff);",
)


def _require_unique(text, anchor):
    count = text.count(anchor)
    if count != 1:
        raise ValueError(
            "anchor must occur exactly once, found %d: %r" % (count, anchor)
        )
    return text.index(anchor)


def _call_end(text, start):
    i = start
    depth = 0
    opened = False
    length = len(text)
    while i < length:
        ch = text[i]
        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < length:
                if text[i] == _BSL:
                    i += 2
                    continue
                if text[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "/" and i + 1 < length and text[i + 1] == "/":
            newline = text.find(_NL, i + 2)
            if newline == -1:
                raise ValueError("unterminated line comment in call")
            i = newline + 1
            continue
        if ch == "/" and i + 1 < length and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                raise ValueError("unterminated block comment in call")
            i = end + 2
            continue
        if ch == "(":
            depth += 1
            opened = True
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced parentheses in call")
        elif ch == ";" and opened and depth == 0:
            return i + 1
        i += 1
    raise ValueError("unterminated call")


def _wrap_call_lines(text, anchors):
    edits = []
    seen_starts = set()
    for anchor in anchors:
        start = _require_unique(text, anchor)
        line_start = text.rfind(_NL, 0, start) + 1
        indent = text[line_start:start]
        if indent.strip():
            raise ValueError("anchor is not at the start of its line: %r" % anchor)
        if line_start in seen_starts:
            raise ValueError("overlapping call anchors: %r" % anchor)
        seen_starts.add(line_start)

        end = _call_end(text, start)
        line_end = text.find(_NL, end)
        if line_end == -1:
            if text[end:].strip():
                raise ValueError("unexpected text after call: %r" % anchor)
            close_pos = len(text)
            close_text = _NL + indent + "}" + _NL
        else:
            if text[end:line_end].strip():
                raise ValueError("unexpected text after call: %r" % anchor)
            close_pos = line_end + 1
            close_text = indent + "}" + _NL

        edits.append((line_start, indent + "if (mShengShowPanelInfo) {" + _NL))
        edits.append((close_pos, close_text))

    by_pos = {}
    for pos, insertion in edits:
        by_pos[pos] = by_pos.get(pos, "") + insertion
    for pos in sorted(by_pos, reverse=True):
        text = text[:pos] + by_pos[pos] + text[pos:]
    return text


def patch_darwin(text):
    decl_pos = _require_unique(text, _DARWIN_DECL_ANCHOR)
    decl_end = decl_pos + len(_DARWIN_DECL_ANCHOR)
    text = text[:decl_end] + FLAG_DECL + _NL + text[decl_end:]
    return _wrap_call_lines(text, _DARWIN_NORMAL_PRINT_ANCHORS)


def patch_framebuffer_log(text):
    pos = _require_unique(text, _FRAMEBUFFER_ANCHOR)
    insert_at = pos + len(_FRAMEBUFFER_ANCHOR)
    return text[:insert_at] + _FRAMEBUFFER_GUARD + text[insert_at:]


def patch_gop_log(text):
    decl_pos = _require_unique(text, _GOP_DECL_ANCHOR)
    decl_end = decl_pos + len(_GOP_DECL_ANCHOR)
    text = text[:decl_end] + FLAG_DECL + _NL + text[decl_end:]
    return _wrap_call_lines(text, _GOP_MARKER_CALL_ANCHORS)
