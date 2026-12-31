"""Package the extension as a VSIX without Node, npm or vsce.

    python tools/build_vsix.py            # -> dist/flow-review-<version>.vsix
    python tools/build_vsix.py --check    # also verify the archive after writing it

A VSIX is a zip with a manifest (extension.vsixmanifest), a content-type map
([Content_Types].xml) and the extension under extension/. The extension has no
build step, so packaging is copying an explicit list of files.

Install the result with:  code --install-extension dist/flow-review-<version>.vsix
"""

import json
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: what ships. Everything else in the repository (tests, tools, docs, examples) stays out.
INCLUDE_FILES = ["package.json", "README.md", "LICENSE", "CHANGELOG.md"]
INCLUDE_DIRS = {"src": (".js",), "media": (".js", ".css", ".svg", ".png", ".md"), "python": (".py", ".toml")}
EXCLUDE_DIR_NAMES = {"__pycache__", ".flowreview"}

CONTENT_TYPES = {
    ".json": "application/json", ".js": "application/javascript", ".css": "text/css",
    ".md": "text/markdown", ".py": "text/x-python", ".svg": "image/svg+xml", ".png": "image/png",
    ".toml": "text/plain", ".txt": "text/plain", ".vsixmanifest": "text/xml",
}


def collect():
    files = []
    for name in INCLUDE_FILES:
        path = os.path.join(REPO, name)
        if os.path.isfile(path):
            files.append((name, path))
    for folder, exts in INCLUDE_DIRS.items():
        base = os.path.join(REPO, folder)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIR_NAMES)
            for filename in sorted(filenames):
                if filename.endswith(exts):
                    full = os.path.join(dirpath, filename)
                    files.append((os.path.relpath(full, REPO).replace(os.sep, "/"), full))
    # the page of the extension shows the README: the pictures in it have to be there
    with open(os.path.join(REPO, "README.md"), encoding="utf-8") as f:
        for name in re.findall(r"!\[[^\]]*\]\((docs/screenshots/[\w.-]+\.png)\)", f.read()):
            files.append((name, os.path.join(REPO, name)))
    return files


def manifest(pkg):
    categories = ",".join(pkg.get("categories", []))
    tags = ",".join(pkg.get("keywords", []))
    assets = ['<Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />',
              '<Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true" />',
              '<Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true" />']
    if pkg.get("icon"):
        assets.append('<Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/%s" Addressable="true" />'
                      % escape(pkg["icon"]))
    if os.path.isfile(os.path.join(REPO, "CHANGELOG.md")):
        assets.append('<Asset Type="Microsoft.VisualStudio.Services.Content.Changelog" Path="extension/CHANGELOG.md" Addressable="true" />')
    icon = '<Icon>extension/%s</Icon>' % escape(pkg["icon"]) if pkg.get("icon") else ""
    return """<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{name}" Version="{version}" Publisher="{publisher}" />
    <DisplayName>{display}</DisplayName>
    <Description xml:space="preserve">{description}</Description>
    <Tags>{tags}</Tags>
    <Categories>{categories}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="{kind}" />
      <Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value="" />
      <Property Id="Microsoft.VisualStudio.Services.GitHubFlavoredMarkdown" Value="true" />
      <Property Id="Microsoft.VisualStudio.Services.Content.Pricing" Value="Free" />
    </Properties>
    <License>extension/LICENSE.txt</License>
    {icon}
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code" />
  </Installation>
  <Dependencies />
  <Assets>
    {assets}
  </Assets>
</PackageManifest>
""".format(name=escape(pkg["name"]), version=escape(pkg["version"]), publisher=escape(pkg["publisher"]),
           display=escape(pkg.get("displayName", pkg["name"])), description=escape(pkg.get("description", "")),
           tags=escape(tags), categories=escape(categories), engine=escape(pkg["engines"]["vscode"]),
           kind=escape(",".join(pkg.get("extensionKind", ["workspace"]))), icon=icon,
           assets="\n    ".join(assets))


def content_types(exts):
    rows = ['<Default Extension="%s" ContentType="%s" />' % (ext, CONTENT_TYPES[ext]) for ext in sorted(exts)]
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n  %s\n</Types>\n'
            % "\n  ".join(rows))


def problems(pkg, files):
    """Things that would make the package broken or misleading. Empty list = good."""
    out = []
    names = {name for name, _ in files}
    for needed in ("package.json", "README.md", "LICENSE", pkg["main"].lstrip("./"),
                   "python/flowreview_cli.py", "python/flowreview/analyzer.py", "media/main.js",
                   "media/style.css"):
        if needed not in names:
            out.append("missing from the package: %s" % needed)
    if pkg.get("icon") and pkg["icon"] not in names:
        out.append("icon %s is missing (run python tools/make_icon.py)" % pkg["icon"])
    declared = {c["command"] for c in pkg["contributes"]["commands"]}
    with open(os.path.join(REPO, "src", "extension.js"), encoding="utf-8") as f:
        source = f.read()
    for command in sorted(declared):
        if "'%s'" % command not in source:
            out.append("command %s is declared in package.json but never registered" % command)
    for name in names:
        if "__pycache__" in name or name.endswith(".pyc"):
            out.append("bytecode in the package: %s" % name)
    return out


def build(check=False):
    with open(os.path.join(REPO, "package.json"), encoding="utf-8") as f:
        pkg = json.load(f)
    files = collect()
    bad = problems(pkg, files)
    if bad:
        raise SystemExit("not packaging:\n  " + "\n  ".join(bad))
    out_dir = os.path.join(REPO, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "%s-%s.vsix" % (pkg["name"], pkg["version"]))
    exts = {".vsixmanifest", ".json", ".txt"}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        entries = []
        for name, path in files:
            arc = "extension/" + ("LICENSE.txt" if name == "LICENSE" else name)
            exts.add(os.path.splitext(arc)[1].lower())
            entries.append((arc, path))
        z.writestr("extension.vsixmanifest", manifest(pkg))
        z.writestr("[Content_Types].xml", content_types(exts))
        for arc, path in entries:
            info = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))    # reproducible archive
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(path, "rb") as f:
                z.writestr(info, f.read())
    size = os.path.getsize(out)
    print("wrote %s (%d files, %.0f KB)" % (os.path.relpath(out, REPO), len(files), size / 1024))
    if check:
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            assert z.testzip() is None, "corrupt archive"
            inner = json.loads(z.read("extension/package.json").decode("utf-8"))
            assert inner["version"] == pkg["version"]
            assert "extension.vsixmanifest" in names and "[Content_Types].xml" in names
            assert not any(n.startswith("extension/tests") or n.startswith("extension/tools") for n in names)
        print("archive verified: %d entries, manifest and content types present" % len(names))
    return out


if __name__ == "__main__":
    build(check="--check" in sys.argv)
