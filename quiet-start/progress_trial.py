#!/usr/bin/env python3
"""Patch UniXNULib sources so only a splash auto-boot adds -noprogress."""

import sys
from pathlib import Path

EDITS = {
    "Internal.h": [(
        b"  BOOLEAN                         SplashAllowed;    ///< Clean config and driver injection for the splash.\n"
        b"} UNIXNU_UI;",
        b"  BOOLEAN                         SplashAllowed;    ///< Clean config and driver injection for the splash.\n"
        b"  BOOLEAN                         SplashAutoBoot;\n"
        b"} UNIXNU_UI;",
    )],
    "Menu.c": [(
        b"  UNIXNU_SPLASH_RESULT  Splash;\n"
        b"\n"
        b"  Splash = UniXNUSplashShow (Ui, Config, Countdown);\n"
        b"  if (Splash == UniXNUSplashBoot) {\n"
        b"    UniXNULog (\"menu: splash done, booting default %u\", (UINT32)Config->DefaultIndex);\n"
        b"    return Config->DefaultIndex;\n"
        b"  }",
        b"  UNIXNU_SPLASH_RESULT  Splash;\n"
        b"\n"
        b"  Ui->SplashAutoBoot = FALSE;\n"
        b"  Splash = UniXNUSplashShow (Ui, Config, Countdown);\n"
        b"  if (Splash == UniXNUSplashBoot) {\n"
        b"    Ui->SplashAutoBoot = TRUE;\n"
        b"    UniXNULog (\"menu: splash done, booting default %u\", (UINT32)Config->DefaultIndex);\n"
        b"    return Config->DefaultIndex;\n"
        b"  }",
    )],
    "Main.c": [
        (
            b"EFI_STATUS\n"
            b"EFIAPI\n"
            b"UniXNURun (",
            b"STATIC\n"
            b"BOOLEAN\n"
            b"UniXNUTrialHasVerboseFlag (\n"
            b"  IN CONST CHAR16  *Args\n"
            b"  )\n"
            b"{\n"
            b"  UINTN  Index;\n"
            b"\n"
            b"  if (Args == NULL) {\n"
            b"    return FALSE;\n"
            b"  }\n"
            b"\n"
            b"  for (Index = 0; Args[Index] != L'\\0'; Index++) {\n"
            b"    if ((Args[Index] == L'-') &&\n"
            b"        (Args[Index + 1] == L'v') &&\n"
            b"        ((Index == 0) || (Args[Index - 1] == L' ') || (Args[Index - 1] == L'\\t')) &&\n"
            b"        ((Args[Index + 2] == L'\\0') || (Args[Index + 2] == L' ') || (Args[Index + 2] == L'\\t')))\n"
            b"    {\n"
            b"      return TRUE;\n"
            b"    }\n"
            b"  }\n"
            b"\n"
            b"  return FALSE;\n"
            b"}\n"
            b"\n"
            b"EFI_STATUS\n"
            b"EFIAPI\n"
            b"UniXNURun (",
        ),
        (
            b"  UNIXNU_ENTRY         *Entry;\n"
            b"  UNIXNU_ENTRY         BootCopy;",
            b"  UNIXNU_ENTRY         *Entry;\n"
            b"  UNIXNU_ENTRY         BootCopy;\n"
            b"  CHAR16           TrialArgs[1024];",
        ),
        (
            b"    Status = UniXNUBootEntry (ImageHandle, &Config, &BootCopy);",
            b"    if (Ui.SplashAutoBoot &&\n"
            b"        Countdown &&\n"
            b"        (Index == Config.DefaultIndex) &&\n"
            b"        (Entry->Type == UniXNUEntryXnu) &&\n"
            b"        (Entry->Id != NULL) &&\n"
            b"        (AsciiStrCmp (Entry->Id, \"xnu\") == 0) &&\n"
            b"        (Entry->Title != NULL) &&\n"
            b"        (StrCmp (Entry->Title, L\"Boot\") == 0) &&\n"
            b"        (Entry->Confirm == NULL) &&\n"
            b"        (Entry->ConfirmTitles == NULL) &&\n"
            b"        (Entry->ConfirmArgs == NULL) &&\n"
            b"        (Entry->ConfirmCount == 0) &&\n"
            b"        (Entry->Args != NULL) &&\n"
            b"        (Entry->Args[0] != L'\\0') &&\n"
            b"        (StrStr (Entry->Args, L\"data-reset=\") == NULL) &&\n"
            b"        (StrStr (Entry->Args, L\"-noprogress\") == NULL) &&\n"
            b"        (!UniXNUTrialHasVerboseFlag (Entry->Args)) &&\n"
            b"        (StrStr (Entry->Args, L\"-progress\") == NULL))\n"
            b"    {\n"
            b"      UINTN  ArgsLen;\n"
            b"\n"
            b"      ArgsLen = StrLen (Entry->Args);\n"
            b"      if ((ArgsLen + sizeof (L\" -noprogress\") / sizeof (CHAR16)) <= (sizeof (TrialArgs) / sizeof (TrialArgs[0]))) {\n"
            b"        CopyMem (TrialArgs, Entry->Args, ArgsLen * sizeof (CHAR16));\n"
            b"        CopyMem (TrialArgs + ArgsLen, L\" -noprogress\", sizeof (L\" -noprogress\"));\n"
            b"        BootCopy.Args = TrialArgs;\n"
            b"      }\n"
            b"    }\n"
            b"\n"
            b"    Status = UniXNUBootEntry (ImageHandle, &Config, &BootCopy);",
        ),
    ],
}


def main():
    if len(sys.argv) != 2:
        print("usage: python3 progress_trial.py /path/to/UniXNULib", file=sys.stderr)
        return 2

    root = Path(sys.argv[1])
    if not root.is_dir():
        print("error: target directory is not accessible", file=sys.stderr)
        return 1

    updated = {}
    try:
        for name, replacements in EDITS.items():
            data = (root / name).read_bytes()
            for old, _ in replacements:
                count = data.count(old)
                if count != 1:
                    print(f"error: {name}: expected 1 unique anchor, found {count}", file=sys.stderr)
                    return 1
            for old, new in replacements:
                data = data.replace(old, new, 1)
            updated[name] = data
    except OSError:
        print("error: required source file could not be read", file=sys.stderr)
        return 1

    try:
        for name, data in updated.items():
            (root / name).write_bytes(data)
    except OSError:
        print("error: source file could not be written", file=sys.stderr)
        return 1

    print("patched 3 source files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
