from glob import glob
import os
import hashlib
import json
import shutil
import re
import subprocess
import fnmatch
from string import Template
from typing import Dict, Any, List, Optional, Tuple

from ..defs.logIt import printIt, label, cStr, color
from ..defs.utilities import calculate_md5, split_args, safe_input
from ..classes.optSwitches import getCmdSwitchOptions
from ..classes.CommandManager import command_manager


class TemplateSyncer:
    """Handles synchronization of template-generated files by creating new template files"""

    def __init__(self, argParse):

        # Use current working directory as project root
        self.project_root = os.getcwd()
        self.package_name = os.path.basename(self.project_root)
        self.sync_data_file = os.path.join(self.project_root, "genTempSyncData.json")
        self.new_templates_dir = os.path.join(self.project_root, "newTemplates")
        self.sync_data = {}
        self.args = argParse.args  # Store args for use in track/untrack methods
        self.arguments = self.args.arguments
        cmd_flags = getCmdSwitchOptions("tmplMgt")
        self.run_black = cmd_flags.get("black", True)
        self.force = cmd_flags.get("force", False)
        # Non-interactive mode: accept multiple ways to enable "defaults/no prompts"
        # - project switch 'd' (e.g., +d to persist defaults)
        # - named switch 'defaults'
        # - argParse attribute 'd' or 'defaults'
        # - environment variable CMD2PACKS_NONINTERACTIVE=1
        env_nonint = os.environ.get("CMD2PACKS_NONINTERACTIVE") in ("1", "true", "True")
        self.non_interactive = bool(
            cmd_flags.get("d", False)
            or cmd_flags.get("defaults", False)
            or getattr(self.args, "d", False)
            or getattr(self.args, "defaults", False)
            or env_nonint
        )

        # Check if newTemplates directory is missing
        self.temp_force_due_to_missing_dir = False
        if not os.path.exists(self.new_templates_dir):
            self.temp_force_due_to_missing_dir = True
            printIt("newTemplates directory missing", label.INFO)

        # Load the sync data file into self.sync_data
        self._load_sync_data()
        # Normalize tempFileName entries to ensure templates map under
        # src/<pkg>/templates/<pkg>/... (fixes misplaced 'src/' segments)
        try:
            self._normalize_tempFileName_entries()
        except Exception:
            pass

        self.packageTemplatePath = os.path.join(
            self.project_root, "src", self.package_name, "templates", self.package_name
        )

    def is_force_mode(self) -> bool:
        """Check if force mode is active (either from cmdrc or temporary due to missing directory)"""
        return self.force or self.temp_force_due_to_missing_dir

    def _load_sync_data(self):
        """Load the synchronization data from JSON file in current working directory"""
        if not os.path.exists(self.sync_data_file):
            # Fall back: create a minimal sync data file based on pyproject.toml
            printIt(
                f"genTempSyncData.json not found in current directory: {self.project_root}",
                label.WARN,
            )
            printIt("Creating fallback genTempSyncData.json from pyproject.toml", label.INFO)
            fields = self._read_pyproject_fields()
            pack_name = fields.get("name", "")
            do_not_track = [
                "*__pycache__*",
                "*__init__*",
                "*__main__*",
                "*__pyproject__*",
                "*__setup__*",
                "*__version__*",
                "*__sync__*",
                "*__template__*",
                "*__test__*",
                "*__temp__*",
                f"{pack_name}.egg-info",
                "*__genTempSyncData__*",
                "env/**/*",
                "scripts/**/*",
                "genTempSyncData.json",
                f"src/{pack_name}/commands/commands.json",
                f"src/{pack_name}/templates/**/*",
                f"src/{pack_name}/proj_templates/**/*",
                "newTemplates/**/*",
            ]
            self.sync_data = {"fields": fields, "doNotTrack": do_not_track}
            # Save new sync data file
            self._save_sync_data()
            printIt("Wrote fallback genTempSyncData.json", label.INFO)
            return

        try:
            with open(self.sync_data_file, "r", encoding="utf-8") as f:
                self.sync_data = json.load(f)
            # Prune any tracked entries matching doNotTrack patterns
            try:
                self._prune_do_not_track_entries()
            except Exception:
                # Do not fail load on prune errors
                pass

            # Normalize tracked keys: convert absolute paths inside project into project-relative
            keys_to_normalize = []
            for key in list(self.sync_data.keys()):
                if key in ("fields", "doNotTrack"):
                    continue
                # convert absolute -> relative when possible and normalize './' prefixes
                try:
                    if os.path.isabs(key):
                        rel = os.path.relpath(key, self.project_root)
                        norm = os.path.normpath(rel)
                        if norm != key:
                            keys_to_normalize.append((key, norm))
                    else:
                        norm = os.path.normpath(key)
                        if norm != key:
                            keys_to_normalize.append((key, norm))
                except Exception:
                    continue

            for oldk, newk in keys_to_normalize:
                try:
                    self.sync_data[newk] = self.sync_data.pop(oldk)
                except Exception:
                    pass

            # If we normalized any keys, persist the updated structure
            if keys_to_normalize:
                try:
                    self._save_sync_data()
                except Exception:
                    pass

            # Clean up entries for files that no longer exist
            initial_count = len(
                [k for k, v in self.sync_data.items() if k not in ("fields", "doNotTrack") and isinstance(v, dict)]
            )
            self._cleanup_missing_files()
            final_count = len(
                [k for k, v in self.sync_data.items() if k not in ("fields", "doNotTrack") and isinstance(v, dict)]
            )

            if initial_count > final_count:
                printIt(
                    f"Cleaned up {initial_count - final_count} entries for missing files",
                    label.INFO,
                )
                # Save the cleaned data immediately
                self._save_sync_data()

            # get consistent tracked-file count that excludes metadata keys
            # tracked_count = final_count
            # printIt(f"Tracking {tracked_count} files", label.TRACKED)
        except Exception as e:
            # Attempt basic repair if the file is corrupt
            printIt(f"Error loading sync data (attempting repair): {e}", label.ERROR)
            try:
                # backup into genTempSyncData_bak and rotate old backups (keep 5 newest)
                bak_path = self._backup_sync_file_and_rotate(keep=5)
                # then attempt repair using the content (previously read into variable 'text' or re-read)
                with open(self.sync_data_file, "r", encoding="utf-8", errors="ignore") as f:
                    raw_text = f.read()
                repaired = self._attempt_repair_from_text(raw_text)
                if repaired:
                    self.sync_data = repaired
                    # Ensure repaired data does not include doNotTrack-matching entries
                    try:
                        self._prune_do_not_track_entries()
                    except Exception:
                        pass
                    self._save_sync_data()
                    printIt("Repaired genTempSyncData.json and saved", label.INFO)
                else:
                    printIt(
                        "No recoverable entries found; creating fallback genTempSyncData.json",
                        label.WARN,
                    )
                    fields = self._read_pyproject_fields()
                    pack_name = fields.get("name", "")
                    do_not_track = [
                        "*__pycache__*",
                        "genTempSyncData.json",
                        f"src/{pack_name}/commands/commands.json",
                        f"src/{pack_name}/templates/**/*",
                        f"src/{pack_name}/proj_templates/**/*",
                    ]
                    self.sync_data = {"fields": fields, "doNotTrack": do_not_track}
                    self._save_sync_data()
                    printIt("Wrote fallback genTempSyncData.json", label.INFO)
            except Exception as e2:
                printIt(f"Repair failed: {e2}", label.ERROR)

            return

    def _save_sync_data(self):
        """Save the synchronization data back to JSON file"""
        try:
            with open(self.sync_data_file, "w", encoding="utf-8") as f:
                json.dump(self.sync_data, f, indent=4, ensure_ascii=False)
            # printIt(
            #     f"Update sync data in {cStr(os.path.basename(self.sync_data_file),color.YELLOW)}",
            #     label.SAVED,
            # )
        except Exception as e:
            printIt(f"Error saving sync data: {e}", label.ERROR)

    def _prune_do_not_track_entries(self):
        """Remove tracked entries that match doNotTrack patterns.

        This is a best-effort cleanup to keep genTempSyncData.json from
        containing keys that are explicitly excluded via `doNotTrack`.
        """
        # If there's no doNotTrack list, nothing to prune
        do_not_track = self.sync_data.get("doNotTrack", [])
        if not do_not_track:
            return

        removed_from_dnt = []
        # Iterate over a snapshot of keys to allow deletion while iterating
        for key in list(self.sync_data.keys()):
            if key in ("fields", "doNotTrack"):
                continue

            # Delegate matching logic to _is_do_not_track to avoid duplication
            try:
                # _is_do_not_track accepts either a project-relative or absolute path
                if self._is_do_not_track(key):
                    removed_from_dnt.append(key)
                    del self.sync_data[key]
            except Exception:
                # Be tolerant: don't fail pruning for a single bad key
                continue

        if removed_from_dnt:
            printIt(
                f"Removed {len(removed_from_dnt)} tracked entries matching doNotTrack",
                label.INFO,
            )

    def _is_do_not_track(self, file_path: str) -> bool:
        """Return True if file_path matches any doNotTrack entry.

        Uses the same matching rules as pruning: exact matches, fnmatch globs,
        and permissive handling for '**' patterns.
        """
        do_not_track = self.sync_data.get("doNotTrack", [])
        if not do_not_track:
            return False

        try:
            rel_key = os.path.relpath(file_path, self.project_root)
        except Exception:
            rel_key = file_path

        filename = os.path.basename(rel_key)

        for pattern in do_not_track:
            # exact path
            if not ("*" in pattern or "?" in pattern or "[" in pattern):
                if rel_key == pattern or file_path == pattern:
                    return True

            # directory-prefix '/**' handling
            if "/**" in pattern:
                prefix = pattern.split("/**", 1)[0]
                if rel_key == prefix or rel_key.startswith(prefix + os.sep):
                    return True

            # normalized fnmatch variants
            norm_variants = [pattern]
            if "**/*" in pattern:
                norm_variants.append(pattern.replace("**/*", "*"))
            if "**" in pattern:
                norm_variants.append(pattern.replace("**", "*"))

            for p in norm_variants:
                if fnmatch.fnmatch(rel_key, p) or fnmatch.fnmatch(filename, p):
                    return True

        return False

    # Note: safe_input is provided by src/pi/defs/utilities.safe_input

    def _read_pyproject_fields(self) -> Dict[str, str]:
        """Read basic fields from pyproject.toml (best-effort simple parse)

        This extracts common fields used by templates: name, version, description, readme, license.
        It is intentionally simple to avoid adding external toml dependencies.
        """
        fields = {
            "name": "",
            "version": "",
            "description": "",
            "readme": "",
            "license": "",
            "authors": "",
            "authorsEmail": "",
            "maintainers": "",
            "maintainersEmail": "",
            "classifiers": "",
        }

        pyproject_path = os.path.join(self.project_root, "pyproject.toml")
        if not os.path.exists(pyproject_path):
            return fields

        try:
            with open(pyproject_path, "r", encoding="utf-8") as f:
                text = f.read()

            # Simple regex-style parsing: look for name = "..." etc.
            def find_value(key: str) -> str:
                m = re.search(rf'^{key}\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
                return m.group(1) if m else ""

            fields["name"] = find_value("name") or fields["name"]
            fields["version"] = find_value("version") or fields["version"]
            fields["description"] = find_value("description") or fields["description"]
            fields["readme"] = find_value("readme") or fields["readme"]
            fields["license"] = find_value("license") or fields["license"]

            # authors and maintainers may be present in several formats; try simple patterns
            m_auth = re.search(r"authors\s*=\s*\[([^\]]+)\]", text, flags=re.MULTILINE)
            if m_auth:
                # try to extract first string or name field
                auth_text = m_auth.group(1)
                m_name = re.search(r'name\s*=\s*"([^"]+)"', auth_text)
                if m_name:
                    fields["authors"] = m_name.group(1)
                else:
                    m_simple = re.search(r'"([^"]+)"', auth_text)
                    if m_simple:
                        fields["authors"] = m_simple.group(1)

        except Exception as e:
            printIt(f"Error reading pyproject.toml: {e}", label.WARN)

        # Mark git_initialized default true if not present
        fields.setdefault("git_initialized", "True")
        return fields

    def _attempt_repair_from_text(self, raw_text: str) -> Optional[Dict[str, Any]]:
        """Attempt a best-effort repair of a corrupt genTempSyncData.json file.

        - Backs up original file before calling.
        - Extracts 'fields' and 'doNotTrack' blocks if present.
        - Finds top-level keys that look like tracked file paths and keeps those whose files exist
          (or if user confirms keeping missing entries; default is yes).
        - Populates missing fileMD5/tempMD5 when possible.
        Returns a repaired sync_data dict or None if nothing recovered.
        """
        repaired: Dict[str, Any] = {}

        # Extract fields block
        try:
            m_fields = re.search(r'"fields"\s*:\s*\{', raw_text)
            if m_fields:
                start = m_fields.start()
                # find matching braces from the { position
                idx = raw_text.find("{", start)
                stack = []
                end_idx = None
                for i in range(idx, len(raw_text)):
                    if raw_text[i] == "{":
                        stack.append(i)
                    elif raw_text[i] == "}":
                        stack.pop()
                        if not stack:
                            end_idx = i
                            break
                if end_idx:
                    fields_text = raw_text[m_fields.start() : end_idx + 1]
                    # massage to valid json: ensure the '"fields":' part
                    try:
                        obj = json.loads("{" + fields_text.split("{", 1)[1])
                        repaired["fields"] = obj
                    except Exception:
                        # ignore parse failure; will fallback to pyproject
                        pass
        except Exception:
            pass

        # Extract doNotTrack array if present
        try:
            m_dnt = re.search(r'"doNotTrack"\s*:\s*\[', raw_text)
            if m_dnt:
                idx = raw_text.find("[", m_dnt.start())
                stack = []
                end_idx = None
                for i in range(idx, len(raw_text)):
                    if raw_text[i] == "[":
                        stack.append(i)
                    elif raw_text[i] == "]":
                        stack.pop()
                        if not stack:
                            end_idx = i
                            break
                if end_idx:
                    arr_text = raw_text[idx : end_idx + 1]
                    try:
                        dnt = json.loads(arr_text)
                        repaired["doNotTrack"] = dnt
                    except Exception:
                        pass
        except Exception:
            pass

        # Find candidate top-level tracked keys that look like paths
        # Pattern: "some/path/to/file.ext": {
        pattern = re.compile(r'"(/?[^"\n]+?/[^"\n]+?)"\s*:\s*\{')
        found = list(pattern.finditer(raw_text))
        if not found:
            # nothing to repair
            return repaired if repaired else None

        kept_any = False
        for m in found:
            key = m.group(1)
            # extract object starting from the { after this match
            obj_start = raw_text.find("{", m.end() - 1)
            if obj_start == -1:
                continue
            stack = []
            end_idx = None
            for i in range(obj_start, len(raw_text)):
                if raw_text[i] == "{":
                    stack.append(i)
                elif raw_text[i] == "}":
                    stack.pop()
                    if not stack:
                        end_idx = i
                        break
            obj = {}
            if end_idx:
                obj_text = raw_text[obj_start : end_idx + 1]
                try:
                    obj = json.loads(obj_text)
                except Exception:
                    obj = {}

            # Determine filesystem path to check existence
            fs_path = key
            if not os.path.isabs(fs_path):
                fs_path = os.path.join(self.project_root, fs_path)

            exists = os.path.exists(fs_path)

            # Prompt user if file not found (default yes)
            keep = True
            if not exists:
                if getattr(self, "non_interactive", False):
                    # Non-interactive mode: default to keeping the entry
                    keep = True
                else:
                    try:
                        prompt = f"File for tracked key '{key}' not found. Keep this tracking entry? [Y/n]: "
                        resp = safe_input(prompt).strip()
                        if resp.lower().startswith("n"):
                            keep = False
                    except Exception:
                        # non-interactive environment fallback
                        keep = True

            if not keep:
                continue

            # Populate fileMD5 if missing/blank
            if (not obj) or ("fileMD5" not in obj) or (not obj.get("fileMD5")):
                try:
                    if os.path.exists(fs_path):
                        # Overwrite empty or missing fileMD5
                        obj["fileMD5"] = calculate_md5(fs_path)
                except Exception:
                    pass

            # Populate tempMD5 if tempFileName present and tempMD5 blank
            temp_fn = obj.get("tempFileName") if isinstance(obj, dict) else None
            if temp_fn and ("tempMD5" not in obj or not obj.get("tempMD5")):
                temp_path = temp_fn
                if not os.path.isabs(temp_path):
                    temp_path = os.path.join(self.project_root, temp_path)
                try:
                    if os.path.exists(temp_path):
                        # Overwrite empty or missing tempMD5
                        obj["tempMD5"] = calculate_md5(temp_path)
                except Exception:
                    pass

            repaired[key] = obj
            kept_any = True

        if not kept_any and not repaired:
            return None

        # Ensure fields exist
        if "fields" not in repaired:
            repaired["fields"] = self._read_pyproject_fields()
        # Ensure doNotTrack exists
        if "doNotTrack" not in repaired:
            pack_name = repaired["fields"].get("name", "")
            repaired["doNotTrack"] = [
                "*__pycache__*",
                "genTempSyncData.json",
                f"src/{pack_name}/commands/commands.json",
                f"src/{pack_name}/templates/**/*",
                f"src/{pack_name}/proj_templates/**/*",
            ]

        return repaired

    def _cleanup_missing_files(self):
        """Remove entries for files that no longer exist on the filesystem"""
        missing_files = []

        # Check each tracked file (skip 'fields' entry)
        for file_path in list(self.sync_data.keys()):
            if file_path in ["fields", "doNotTrack"]:
                continue

            # Check if file exists
            if not os.path.exists(file_path):
                missing_files.append(file_path)

        # Remove entries for missing files
        for file_path in missing_files:
            del self.sync_data[file_path]
            printIt(
                f"Removed missing file from tracking: {os.path.relpath(file_path, self.project_root)}",
                label.WARN,
            )

    def _get_template_subdirectory(self, file_path: str, temp_file_name: str = "") -> str:
        """Determine the correct subdirectory for a template based on tempFileName from genTempSyncData.json"""
        # First, try to use the provided temp_file_name parameter
        if temp_file_name and temp_file_name != "newMakeTemplate":
            subdir = self._extract_subdirectory_from_temp_filename(temp_file_name)
            if subdir is not None:
                return subdir

        # If temp_file_name not provided or didn't work, look it up in sync_data
        abs_file_path = os.path.abspath(file_path)
        if abs_file_path in self.sync_data:
            file_info = self.sync_data[abs_file_path]
            stored_temp_file_name = file_info.get("tempFileName", "")
            if stored_temp_file_name and stored_temp_file_name != "newMakeTemplate":
                subdir = self._extract_subdirectory_from_temp_filename(stored_temp_file_name)
                if subdir is not None:
                    return subdir

        # Last resort: use hardcoded fallback patterns
        return self._get_fallback_subdirectory(file_path)

    def _resolve_tempfile_path(self, temp_file_name: str) -> Optional[str]:
        """Resolve a tempFileName to an absolute path if possible.

        Resolution order:
        1. If temp_file_name is absolute and exists -> return abs path.
        2. If relative, try project_root + temp_file_name.
        3. Normalize duplicated 'src/src/' prefixes and retry.
        4. If fields.name present, try src/<pkg>/templates/<rest> when appropriate.
        Returns absolute path string if found, else None.
        """
        if not temp_file_name:
            return None

        # 1) Absolute
        if os.path.isabs(temp_file_name):
            if os.path.exists(temp_file_name):
                return os.path.abspath(temp_file_name)
            return None

        # 2) Try project root
        cand = os.path.abspath(os.path.join(self.project_root, temp_file_name))
        if os.path.exists(cand):
            return cand

        # 3) Normalize duplicate src/src/ prefix
        norm_tf = temp_file_name
        while norm_tf.startswith("src/src/"):
            norm_tf = norm_tf[len("src/") :]
        if norm_tf != temp_file_name:
            cand = os.path.abspath(os.path.join(self.project_root, norm_tf))
            if os.path.exists(cand):
                return cand

        # 4) Try package-specific templates location using fields.name
        pack_name = ""
        try:
            pack_name = self.sync_data.get("fields", {}).get("name", "")
        except Exception:
            pack_name = ""

        if pack_name:
            # If temp_file_name already contains 'templates/', use the portion after it
            if "templates" in temp_file_name:
                parts = temp_file_name.split("templates", 1)
                rest = parts[1].lstrip(os.sep).lstrip("/")
                cand = os.path.abspath(os.path.join(self.project_root, "src", pack_name, "templates", rest))
                if os.path.exists(cand):
                    return cand
            # Otherwise, assume the temp_file_name is the path under templates
            cand = os.path.abspath(os.path.join(self.project_root, "src", pack_name, "templates", temp_file_name))
            if os.path.exists(cand):
                return cand

        return None

    def _normalize_tempFileName_entries(self) -> bool:
        """Normalize tempFileName entries in self.sync_data in-place.

        Rules:
        - If absolute and inside project_root -> convert to project-relative path.
        - If starts with 'src/' but missing package 'src/<pkg>/templates', rewrite to
          'src/<pkg>/templates/<rest-after-src>'.
        - Strip duplicate 'src/src/' if present.

        Returns True if any changes were made.
        """
        changed = False
        proj = self.project_root
        try:
            pkg_name = self.sync_data.get("fields", {}).get("name", "pi")
        except Exception:
            pkg_name = "pi"

        for key, val in list(self.sync_data.items()):
            if key in ("fields", "doNotTrack"):
                continue
            if not isinstance(val, dict):
                continue
            tf = val.get("tempFileName")
            if not tf or not isinstance(tf, str):
                continue

            new_tf = tf

            # Handle paths that reference wrong package name (e.g., piCoding when should be pi)
            # This happens when genTempSyncData.json was copied from another package
            if "/templates/" in new_tf:
                # Extract the package name from the path after templates/
                parts = new_tf.split("/templates/", 1)
                if len(parts) == 2:
                    after_templates = parts[1]
                    # Get the first part which should be the package name
                    path_parts = after_templates.split("/")
                    if path_parts and path_parts[0] != pkg_name:
                        # Replace wrong package name with correct one
                        path_parts[0] = pkg_name
                        after_templates = "/".join(path_parts)
                        # Also ensure the path before /templates/ uses correct package
                        before_templates = parts[0]
                        # Replace any occurrence of wrong package name in the src path
                        if "/src/" in before_templates or before_templates.startswith("src/"):
                            # Rebuild as src/{pkg_name}/templates/{pkg_name}/...
                            new_tf = os.path.normpath(f"src/{pkg_name}/templates/{after_templates}")
                        else:
                            new_tf = os.path.normpath(f"{before_templates}/templates/{after_templates}")

            # Absolute inside project -> make relative
            if os.path.isabs(tf):
                try:
                    rel = os.path.relpath(tf, proj)
                    new_tf = os.path.normpath(rel)
                except Exception:
                    new_tf = tf

            # Strip duplicate src/src/
            if new_tf.startswith("src/src/"):
                new_tf = new_tf[len("src/") :]

            # If starts with src/ but not src/<pkg>/templates, rewrite
            if new_tf.startswith("src/") and not new_tf.startswith(f"src/{pkg_name}/templates"):
                # remove leading 'src/'
                rest = new_tf[len("src/") :]
                new_tf = os.path.normpath(os.path.join("src", pkg_name, "templates", rest))

            # If contains 'src/commands/templates', normalize to src/<pkg>/templates
            if "commands/templates" in new_tf and f"src/{pkg_name}/templates" not in new_tf:
                # find index after 'commands/templates'
                after = new_tf.split("commands/templates", 1)[1].lstrip(os.sep).lstrip("/")
                new_tf = os.path.normpath(os.path.join("src", pkg_name, "templates", after))

            new_tf = os.path.normpath(new_tf)

            # Extra normalization: some tempFileName entries were written with an extra
            # leading 'src/' after the templates directory (e.g. '.../templates/src/..').
            # Also ensure files that originated under src/<pkg>/ are mapped into
            # 'src/<pkg>/templates/<pkg>/...'. Use the tracked key (source path)
            # to infer the proper template subpath when suspicious patterns are detected.
            try:
                src_key = key
                # Only attempt if new_tf contains an unexpected '/templates/src' or startswith 'src/' under templates
                if "/templates/src" in new_tf or new_tf.startswith(os.path.normpath(f"src{os.sep}")):
                    # Determine filename and template filename
                    filename = os.path.basename(src_key)
                    name_without_ext = os.path.splitext(filename)[0]
                    # Choose extension for template: .py for most, _template.json for json
                    ext = os.path.splitext(src_key)[1].lower()
                    if ext == ".json":
                        template_filename = f"{name_without_ext}_template.json"
                    else:
                        template_filename = f"{name_without_ext}_template.py"

                    # If source is under src/<pkg_name>/..., compute relative path under that package
                    pkg_prefix = os.path.normpath(os.path.join("src", pkg_name)) + os.sep
                    if src_key.startswith(pkg_prefix):
                        rel_in_pkg = src_key[len(pkg_prefix) :]
                        desired_rel = os.path.normpath(os.path.join(os.path.dirname(rel_in_pkg), template_filename))
                        # Place under templates/<pkg_name>/<desired_rel>
                        new_tf = os.path.normpath(os.path.join("src", pkg_name, "templates", pkg_name, desired_rel))
                    else:
                        # If source path contains '/tests/' put it under templates/<pkg>/tests/
                        if os.sep + "tests" + os.sep in src_key or src_key.startswith("tests/"):
                            desired_rel = os.path.normpath(os.path.join("tests", template_filename))
                            new_tf = os.path.normpath(os.path.join("src", pkg_name, "templates", pkg_name, desired_rel))
                        else:
                            # Generic fallback: place under templates/<pkg>/<orig-dir>
                            rel_after_src = src_key[len("src/") :] if src_key.startswith("src/") else src_key
                            desired_rel = os.path.normpath(
                                os.path.join(os.path.dirname(rel_after_src), template_filename)
                            )
                            new_tf = os.path.normpath(os.path.join("src", pkg_name, "templates", pkg_name, desired_rel))
            except Exception:
                # If anything goes wrong, keep previously computed new_tf
                pass

            if new_tf != tf:
                val["tempFileName"] = new_tf
                self.sync_data[key] = val
                changed = True

        if changed:
            try:
                self._save_sync_data()
            except Exception:
                pass
        return changed

    def _extract_subdirectory_from_temp_filename(self, temp_file_name: str) -> Optional[str]:
        """Extract subdirectory path from tempFileName field"""
        try:
            # Expected format: /path/to/pi/templates/subdir/filename.py
            # We want to extract the 'subdir' part
            if "/templates/" not in temp_file_name:
                return ""  # Root level if no templates in path

            # Get everything after the first /templates/ occurrence
            template_part = temp_file_name.split("/templates/", 1)[1]

            # Extract the directory part (everything except the filename)
            subdir = os.path.dirname(template_part)

            # Return the subdirectory (could be empty string for root level)
            return subdir

        except Exception as e:
            printIt(
                f"Error extracting subdirectory from tempFileName '{temp_file_name}': {e}",
                label.WARN,
            )
            return None

    def _get_fallback_subdirectory(self, file_path: str) -> str:
        """Fallback method using file path patterns to determine subdirectory"""
        # printIt(
        #     f"Using fallback method to determine template subdirectory for {file_path}",
        #     label.WARN,
        # )
        abs_path = os.path.abspath(file_path)
        rel_path = os.path.relpath(abs_path, self.project_root)

        # Build dynamic package path prefix
        pkg_prefix = f"src/{self.package_name}/"

        # Map file paths to template subdirectories
        if rel_path.startswith(".github/"):
            return ".github"
        elif rel_path.startswith(f"{pkg_prefix}commands/templates/"):
            return f"{self.package_name}/commands/templates"
        elif rel_path.startswith(f"{pkg_prefix}commands/"):
            return f"{self.package_name}/commands"
        elif rel_path.startswith(f"{pkg_prefix}classes/"):
            return f"{self.package_name}/classes"
        elif rel_path.startswith(f"{pkg_prefix}defs/"):
            return f"{self.package_name}/defs"
        elif rel_path.startswith(f"{pkg_prefix}tests/"):
            return f"{self.package_name}/tests"
        elif rel_path.startswith(pkg_prefix):
            return self.package_name
        elif rel_path.startswith("tests/"):
            return f"{self.package_name}/tests"
        elif rel_path in ["pyproject.toml", ".gitignore"] or rel_path.startswith("README"):
            return self.package_name  # Root level files go under package name
        else:
            return self.package_name  # Default to package name root

    def _escape_string_for_template(self, text: str) -> str:
        """Escape special characters in strings for Python template generation"""
        # For multi-line strings in triple quotes, we need to escape backslashes and triple quotes
        escaped = text.replace("\\", "\\\\")  # Escape backslashes first
        escaped = escaped.replace('"""', '\\"\\"\\"')  # Escape triple quotes to \"\"\"
        return escaped

    def convert_source_to_template(self, content: str) -> str:
        """Convert literal field values in content to template placeholders"""
        if "fields" not in self.sync_data:
            return content

        fields = self.sync_data["fields"]
        modified_content = content

        # Create mapping of field names to placeholder names, ordered by specificity
        # (more specific patterns first to avoid partial replacements)
        field_mappings = [
            ("authorsEmail", "authorsEmail"),
            ("maintainersEmail", "maintainersEmail"),
            ("name", "packName"),
            ("version", "version"),
            ("description", "description"),
            ("readme", "readme"),
            ("license", "license"),
            ("authors", "authors"),
            ("maintainers", "maintainers"),
            ("classifiers", "classifiers"),
        ]

        # Replace literal values with placeholders
        for field_key, placeholder_name in field_mappings:
            if field_key in fields and fields[field_key]:
                field_value = str(fields[field_key])
                if field_value and field_value.strip():  # Only replace non-empty values
                    placeholder = "${" + placeholder_name + "}"
                    # Special handling for 'name' field (packName) which appears in compound words
                    if field_key == "name":
                        # Handle compound patterns like "pirc", "syncTemplates", etc.
                        compound_patterns = [
                            (f"{field_value}rc", f"${{{placeholder_name}}}rc"),
                            (
                                f"{field_value}Templates",
                                f"${{{placeholder_name}}}Templates",
                            ),
                            (f".{field_value}rc", f".${{{placeholder_name}}}rc"),
                        ]
                        for compound_pattern, compound_replacement in compound_patterns:
                            modified_content = modified_content.replace(compound_pattern, compound_replacement)
                    # General replacement (exact mtces with and without word boundaries)
                    pattern = r"\b" + re.escape(field_value) + r"\b"
                    modified_content = re.sub(pattern, placeholder, modified_content)
                    # pattern = re.escape(field_value)
                    # modified_content = re.sub(pattern, placeholder, modified_content)

        # After replacing literals with placeholders, escape remaining $ characters
        modified_content = self._escape_literal_dollars(modified_content)

        return modified_content

    def _escape_literal_dollars(self, content: str) -> str:
        """Escape literal $ characters that are not part of valid template placeholders"""

        # Get list of valid placeholder names from field_mappings
        valid_placeholders = [
            "authorsEmail",
            "maintainersEmail",
            "packName",
            "version",
            "description",
            "readme",
            "license",
            "authors",
            "maintainers",
            "classifiers",
        ]

        # Create pattern to match valid placeholders: ${validName}
        valid_placeholder_pattern = r"\$\{(" + "|".join(re.escape(name) for name in valid_placeholders) + r")\}"

        # Find all $ characters and their positions
        result = []
        i = 0

        def _trailing_dollar_count(res_list: List[str]) -> int:
            if not res_list:
                return 0
            # Count trailing $ characters across the assembled tail of result fragments.
            # Joining is fine here because inputs are small in tests and this keeps
            # the logic straightforward and correct when previous appends were
            # broken into multiple list entries.
            tail = "".join(res_list)
            cnt = 0
            for ch in reversed(tail):
                if ch == "$":
                    cnt += 1
                else:
                    break
            return cnt

        while i < len(content):
            if content[i] == "$":
                # Try to match a valid placeholder at this position
                remaining_content = content[i:]
                match = re.match(valid_placeholder_pattern, remaining_content)
                if match:
                    # This is a valid placeholder, keep it as is
                    result.append(match.group(0))
                    i += len(match.group(0))
                else:
                    # Literal $ - escape it as $ but make sure we never create more than
                    # two $ characters in a row in the output.
                    prev_trail = _trailing_dollar_count(result)
                    if prev_trail == 0:
                        # If the next character starts another "$" which in turn
                        # begins a valid placeholder (e.g. input "\$\$\{packName}"),
                        # append only a single "$" here so the following match
                        # will produce the placeholder with its leading "$",
                        # keeping the total dollar-run length <= 2.
                        if (
                            i + 1 < len(content)
                            and content[i + 1] == "$"
                            and re.match(valid_placeholder_pattern, content[i + 1 :])
                        ):
                            result.append("$")
                        else:
                            # Append the escaped pair as a single fragment to avoid
                            # creating multiple list entries that confuse trailing
                            # dollar counting.
                            result.append("$")
                            result.append("$")
                    elif prev_trail == 1:
                        # Only append a single "$" so total becomes two
                        result.append("$")
                    else:
                        # prev_trail >= 2: cannot append more $ without exceeding limit.
                        # Skip this dollar (drop it) to enforce the <=2 constraint.
                        # (This preserves template validity and prevents runs >2.)
                        pass
                    i += 1
            else:
                result.append(content[i])
                i += 1

        return "".join(result)

    def _substitute_template_fields(self, template_content: str, fields: Dict[str, Any]) -> str:
        """Substitute field placeholders in template content"""
        try:
            # Use string.Template for safe substitution
            template = Template(template_content)
            return template.safe_substitute(fields)
        except Exception as e:
            printIt(f"Error substituting template fields: {e}", label.WARN)
            return template_content

    def _extract_command_json_dict(self, file_path: str) -> Optional[str]:
        """Extract commandJsonDict from a source file"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                file_content = f.read()

            # Look for commandJsonDict = { ... } with proper brace mtcing
            lines = file_content.split("\n")
            start_line = -1
            end_line = -1
            brace_count = 0
            in_dict = False

            for i, line in enumerate(lines):
                if "commandJsonDict" in line and "=" in line and "{" in line:
                    start_line = i
                    in_dict = True
                    brace_count = line.count("{") - line.count("}")
                elif in_dict:
                    brace_count += line.count("{") - line.count("}")
                    if brace_count == 0:
                        end_line = i
                        break

            if start_line != -1 and end_line != -1:
                # Extract the dictionary content
                dict_lines = lines[start_line : end_line + 1]
                dict_content = "\n".join(dict_lines)

                # Remove the variable assignment part to get just the dictionary
                dict_content = dict_content.split("=", 1)[1].strip()

                try:
                    # Use eval to parse Python dict syntax
                    json_data = eval(dict_content)
                    return json.dumps(json_data, indent=2, ensure_ascii=False)
                except Exception as e:
                    printIt(
                        f"Error parsing commandJsonDict from {file_path}: {e}",
                        label.WARN,
                    )
                    return None

            return None
        except Exception as e:
            printIt(f"Error reading file {file_path}: {e}", label.WARN)
            return None

    def _build_complete_commands_json_dict(self) -> str:
        """Build complete commandsJsonDict from all command files in the sync data"""
        commands_dict = {
            "switchFlags": {},
            "description": "Dictionary of commands, their discription and swtces, and their argument discriptions.",
            "_globalSwtceFlags": {},
        }

        # Collect command JSONs from all command files
        commands_dir = os.path.join(self.project_root, "src", "pi", "commands")

        for file_path, file_info in self.sync_data.items():
            if file_path == "fields":  # Skip the fields section
                continue

            if not isinstance(file_info, dict):
                continue

            # Check if this is a command file
            file_dir = os.path.dirname(os.path.abspath(file_path))
            if file_dir.startswith(commands_dir) and file_path.endswith(".py"):
                # Extract command JSON from this file
                command_json_dict = self._extract_command_json_dict(file_path)
                if command_json_dict:
                    try:
                        cmd_data = json.loads(command_json_dict)
                        # Merge command data into the main dict
                        commands_dict.update(cmd_data)
                    except Exception as e:
                        printIt(
                            f"Error parsing command JSON from {file_path}: {e}",
                            label.WARN,
                        )

        return json.dumps(commands_dict, indent=2, ensure_ascii=False)

    def _write_to_template_file(self, template_file_path: str, template_name: str, template_code: str):
        """Write or update template code in a template file, maintaining original structure and order"""
        # Get the original template file from the new templates directory
        template_file_name = os.path.basename(template_file_path)
        original_template_path = os.path.join(self.new_templates_dir, template_file_name)

        # Load original template file to maintain structure
        # printIt(original_template_path.label.DEBUG)
        if os.path.exists(original_template_path):
            with open(original_template_path, "r", encoding="utf-8") as f:
                original_content = f.read()
        else:
            printIt(
                f"Original template file not found: {original_template_path}",
                label.WARN,
            )
            original_content = ""

        # Load existing new template file content if it exists
        if os.path.exists(template_file_path):
            with open(template_file_path, "r", encoding="utf-8") as f:
                existing_content = f.read()
        else:
            existing_content = original_content  # Start with original structure

        # Find and replace the specific template
        import re

        # First, try to find existing template in the content and replace it
        template_pattern = rf"^({re.escape(template_name)}\s*=.*?)(?=^[a-zA-Z_][a-zA-Z0-9_]*\s*=|\Z)"
        mtc = re.search(template_pattern, existing_content, re.MULTILINE | re.DOTALL)

        if mtc:
            # Replace existing template
            new_content = re.sub(
                template_pattern,
                template_code.rstrip(),
                existing_content,
                flags=re.MULTILINE | re.DOTALL,
            )
        else:
            # Template doesn't exist in new file, try to find it in original and replace
            original_mtc = re.search(template_pattern, original_content, re.MULTILINE | re.DOTALL)
            if original_mtc:
                # Add the template in the same position as original
                new_content = re.sub(
                    template_pattern,
                    template_code.rstrip(),
                    original_content,
                    flags=re.MULTILINE | re.DOTALL,
                )

                # Now merge any other updates from existing_content
                if existing_content != original_content:
                    # This is complex - for now, just replace the content
                    new_content = existing_content
                    new_content = re.sub(
                        template_pattern,
                        template_code.rstrip(),
                        new_content,
                        flags=re.MULTILINE | re.DOTALL,
                    )
            else:
                # Template not found anywhere, append at end
                if existing_content and not existing_content.endswith("\n"):
                    existing_content += "\n"
                new_content = existing_content + "\n" + template_code

        # Ensure necessary imports are present
        imports_needed = []
        if "dedent(" in new_content and "from textwrap import dedent" not in new_content:
            imports_needed.append("from textwrap import dedent")
        if "Template(" in new_content and "from string import Template" not in new_content:
            imports_needed.append("from string import Template")

        if imports_needed:
            import_lines = "\n".join(imports_needed) + "\n"
            if new_content.startswith("#!"):
                # Find end of shebang and encoding lines
                lines = new_content.split("\n")
                insert_pos = 0
                for i, line in enumerate(lines):
                    if line.startswith("#") and ("coding" in line or "encoding" in line or line.startswith("#!")):
                        insert_pos = i + 1
                    else:
                        break
                lines.insert(insert_pos, import_lines)
                new_content = "\n".join(lines)
            else:
                new_content = import_lines + "\n" + new_content

        # Ensure the directory exists
        os.makedirs(os.path.dirname(template_file_path), exist_ok=True)

        # Write the file
        with open(template_file_path, "w", encoding="utf-8") as f:
            f.write(new_content)

    def sync_all_files(self, file_patterns: Optional[List[str]] = None) -> bool:
        """Synchronize all tracked files or files matching patterns"""
        if not self.sync_data:
            printIt("No sync data available", label.ERROR)
            return False

        fields = self.sync_data.get("fields", {})
        if not fields:
            printIt("No field data found in sync data", label.WARN)

        # Group files by their template files to process them together
        template_file_groups = {}
        files_to_sync = []

        for file_path, file_info in self.sync_data.items():
            if file_path == "fields":  # Skip the fields section
                continue

            if not isinstance(file_info, dict):
                continue

            # If patterns specified, check if file matches
            if file_patterns:
                matches = False
                for pattern in file_patterns:
                    if pattern in file_path or pattern in os.path.basename(file_path):
                        matches = True
                        break
                if not matches:
                    continue

            # Determine if file should be synced
            should_sync = False
            if self.is_force_mode():
                # Force mode: sync ALL tracked files (either explicit +force or missing directory)
                should_sync = True
            else:
                # Normal mode: only sync modified files
                current_md5 = calculate_md5(file_path)
                stored_md5 = file_info.get("fileMD5", "")
                if current_md5 != stored_md5:
                    should_sync = True
                else:
                    # check if template file is exists in newTemplates and compare with new tranformed template file
                    template_file = file_info.get("tempFileName", "")
                    if template_file:
                        template_file_path = os.path.join(self.project_root, template_file)
                        if not os.path.exists(template_file_path):
                            should_sync = True
                        else:
                            # Compare the existing template file with the newly generated one from source file
                            new_template_code = self.convert_source_to_template(file_path)
                            new_md5 = hashlib.md5(new_template_code.encode("utf-8")).hexdigest()
                            if current_md5 != new_md5:
                                should_sync = True
            if should_sync:
                files_to_sync.append(file_path)

                # Group by template file
                template_file = file_info.get("tempFileName", "")
                if template_file:
                    template_file_name = os.path.basename(template_file)
                    if template_file_name not in template_file_groups:
                        template_file_groups[template_file_name] = []
                    template_file_groups[template_file_name].append((file_path, file_info))

        if not files_to_sync:
            printIt("No files to sync", label.INFO)
            return True
        else:
            if self.temp_force_due_to_missing_dir:
                printIt(
                    f"Missing directory mode: Generating templates for {len(files_to_sync)} tracked files.",
                    label.INFO,
                )
            elif self.force:
                printIt(
                    f"Force mode: Generating templates for {len(files_to_sync)} tracked files.",
                    label.INFO,
                )
            # else:
            #     printIt(f"Generating templates for {len(files_to_sync)} modified files.", label.INFO)

        success_count = 0

        # Process each template file group. Skip the commands_template.json general
        # flow because commands.json has special handling below to generate a single
        # authoritative template file (via CommandManager). This prevents creating
        # duplicate legacy newTemplates/src/commands/commands_template.json files.
        # print(len(template_file_groups))

        # TODO - technical debt - we don't have groups any more - we need to refactor this
        for template_file_name, file_group in template_file_groups.items():
            if template_file_name == "commands_template.json":
                # will be handled by command_manager.generate_commands_template_json()
                continue
            if self._sync_template_file_group(template_file_name, file_group):
                success_count += 1

        # printIt(
        #     f"Generated templates for {success_count}/{len(files_to_sync)} files",
        #     label.INFO,
        # )

        # # Special handling for commands.json: Always generate commands_template.json from tracked Python files
        # commands_json_generated = False
        # try:
        #     # printIt("Generating commands_template.json from tracked Python files...", label.INFO)
        #     if command_manager.generate_commands_template_json():
        #         commands_json_generated = True
        #         # printIt("Generated commands_template.json from commandJsonDict in tracked Python files", label.INFO)

        # except Exception as e:
        #     printIt(f"Error generating commands_template.json: {e}", label.ERROR)

        # Save updated sync data
        if success_count > 0:  # or commands_json_generated:
            self._save_sync_data()

        return True

    def _sync_template_file_group(self, template_file_name: str, file_group: List[Tuple[str, Dict[str, Any]]]) -> bool:
        """Sync a group of files that belong to the same template file"""
        success = False
        # Check if this is using the special newMakeTemplate marker
        # This marker indicates files that are authorized for make action
        if template_file_name == "newMakeTemplate":
            # Create standalone template files for each modified file in this group
            printIt(f"Creating standalone templates for newMakeTemplate group", label.DEBUG)
            return self._create_standalone_templates_for_group(file_group)

        # stats for black formatting
        black_success = 0
        total_files = 0
        all_python_files = self._get_all_python_files()

        # Replace each modified template
        for file_path, file_info in file_group:
            if not os.path.exists(file_path):
                continue
            # Run black formatter if enabled and file is Python`
            if self.run_black and file_path in all_python_files:
                total_files += 1
                black_success += self._run_black_on_file(file_path)

            success = self._make_template_from_file(file_path)

            # Update the MD5 in sync data if file is modified
            current_md5 = calculate_md5(file_path)
            stored_md5 = file_info.get("fileMD5", "")
            if success and current_md5 != stored_md5:
                self.sync_data[file_path]["fileMD5"] = current_md5

        # Report black formatting stats
        if black_success:
            printIt(f"Black formatting {black_success}/{total_files} files", label.INFO)

        return success

    def _create_standalone_templates_for_group(self, file_group: List[Tuple[str, Dict[str, Any]]]) -> bool:
        """Create standalone template files for files in newMakeTemplate group"""
        success_count = 0
        total_processed = 0

        for file_path, file_info in file_group:
            if not os.path.exists(file_path):
                total_processed += 1  # Count as processed (file missing is handled gracefully)
                success_count += 1  # This is not an error condition
                continue

            template_name = file_info.get("template", "")
            if not template_name:
                total_processed += 1  # Count as processed (no template name to work with)
                success_count += 1  # This is not an error condition
                continue

            total_processed += 1  # Count this file as being processed

            # Check if file comes from commands parent directory
            # If so, it should go into the combined cmdTemplate.py file
            file_dir = os.path.dirname(os.path.abspath(file_path))
            commands_dir = os.path.join(self.project_root, "src", "pi", "commands")
            is_from_commands_dir = file_dir.startswith(commands_dir)

            # Check if the template file already exists
            template_exists = self._check_newTemplate_exists(file_path)

            # Check if file is modified
            current_md5 = calculate_md5(file_path)
            stored_md5 = file_info.get("fileMD5", "")
            is_modified = current_md5 != stored_md5

            # Skip if template exists and file is unchanged
            if template_exists and not is_modified:
                if not self.force:
                    success_count += 1  # No work needed - this is success
                    continue

            if self._make_template_from_file(file_path):
                success_count += 1
                # Update the MD5 in sync data
                self.sync_data[file_path]["fileMD5"] = current_md5

        return success_count == total_processed

    def _check_newTemplate_exists(self, file_path: str) -> bool:
        """Check if the template file exists for this source file"""

        testTempPath = self._get_fallback_subdirectory(file_path)
        # Check if standalone template file exists
        filename = os.path.basename(file_path)
        name_without_ext = os.path.splitext(filename)[0]
        file_ext = os.path.splitext(file_path)[1].lower()

        if file_ext == ".json":
            template_filename = filename
        else:
            template_filename = f"{name_without_ext}.py"

        template_file_path = os.path.join(self.new_templates_dir, testTempPath, template_filename)
        return os.path.exists(template_file_path)

    def show_status(self, file_patterns: Optional[List[str]] = None):
        """Show status of all tracked files or files matching patterns"""
        if not self.sync_data:
            printIt("No sync data available", label.ERROR)
            return

        total_files = 0
        ok_files = 0
        modified_files = 0
        missing_files = 0
        modified_file_list = []
        missing_file_list = []

        # Filter files based on patterns if provided
        files_to_check = []
        for file_path, file_info in self.sync_data.items():
            if file_path == "fields":
                continue

            if not isinstance(file_info, dict):
                continue

            # Skip commands.json - it's generated from Python files, not tracked for status
            if file_path.endswith("/commands.json") or file_path.endswith("\\commands.json"):
                continue

            # If patterns specified, check if file matches
            if file_patterns:
                matches = self._matches_any_pattern(file_path, file_info, file_patterns)
                if not matches:
                    continue

            files_to_check.append((file_path, file_info))

        # Ensure every tracked entry has a tempMD5 field. If missing, add a placeholder
        # MD5 (empty-string MD5) so status and downstream tools can rely on its presence.
        placeholder_md5 = hashlib.md5(b"").hexdigest()
        updated = False
        for file_path, file_info in files_to_check:
            if isinstance(file_info, dict) and "tempMD5" not in file_info:
                file_info["tempMD5"] = placeholder_md5
                # also update the main sync_data structure so it will be saved
                try:
                    self.sync_data[file_path]["tempMD5"] = placeholder_md5
                except Exception:
                    self.sync_data[file_path] = file_info
                updated = True

        if updated:
            # Persist the augmentation so genTempSyncData.json contains tempMD5 fields
            try:
                self._save_sync_data()
            except Exception:
                pass

        if not files_to_check:
            if file_patterns:
                printIt(
                    f"No tracked files match patterns: {', '.join(file_patterns)}",
                    label.WARN,
                )
            else:
                printIt("No tracked files found", label.WARN)
            return

        if file_patterns:
            printIt(
                f"Status for files matching patterns: {', '.join(file_patterns)}",
                label.INFO,
            )

        for file_path, file_info in files_to_check:
            total_files += 1

            # Check if file exists and if it's modified
            exists = os.path.exists(file_path)
            if exists:
                current_md5 = calculate_md5(file_path)
                stored_md5 = file_info.get("fileMD5", "")
                if current_md5 == stored_md5:
                    ok_files += 1
                else:
                    modified_files += 1
                    template_name = file_info.get("template", "unknown")
                    modified_file_list.append((file_path, template_name))
            else:
                missing_files += 1
                template_name = file_info.get("template", "unknown")
                missing_file_list.append((file_path, template_name))

        # If newTemplates directory is missing, treat tracked files as unsynced for
        # the purposes of determining which files are 'modified'. We do the rebuild
        # here so the Modified Files listing (printed first) reflects that state.
        if not os.path.exists(self.new_templates_dir):
            # Do not print the summary message here (we print it with the final summary)
            ok_files = 0
            # Rebuild modified_file_list to include all existing tracked files
            modified_file_list = []
            modified_files = 0
            for file_path, file_info in files_to_check:
                if os.path.exists(file_path):
                    modified_files += 1
                    template_name = file_info.get("template", "unknown")
                    modified_file_list.append((file_path, template_name))

        # 1) List modified files (print this section first)
        if modified_file_list:
            printIt("-" * 32, cStr(" Modified Files ", color.YELLOW), "-" * 32)
            for file_path, template_name in modified_file_list:
                # Show relative path if possible
                try:
                    rel_path = os.path.relpath(file_path, self.project_root)
                except ValueError:
                    rel_path = file_path
                printIt(f"{cStr('MODIFIED:', color.YELLOW)} {rel_path}")
                printIt(f"          Template: {template_name}")

        # 2) List untracked files
        if not file_patterns:
            untracked_files = self._discover_untracked_files()
            if untracked_files:
                printIt("-" * 31, cStr(" Untracked Files ", color.CYAN), "-" * 32)
                for file_path in untracked_files:
                    # Show relative path if possible
                    try:
                        rel_path = os.path.relpath(file_path, self.project_root)
                    except ValueError:
                        rel_path = file_path
                    printIt(f"{rel_path}", label.UNTRACKED)
                printIt(
                    f"To track these files, use: {cStr('pi tmplMgt track <file>', color.CYAN)}",
                    label.INDENT,
                )

        # 3) List missing files (if any)
        if missing_file_list:
            printIt("\n" + cStr("Missing files:", color.RED))
            printIt("-" * 80)
            for file_path, template_name in missing_file_list:
                # Show relative path if possible
                try:
                    rel_path = os.path.relpath(file_path, self.project_root)
                except ValueError:
                    rel_path = file_path
                printIt(f"  {cStr('MISSING', color.RED)} {rel_path}")
                printIt(f"          Template: {template_name}")

        # Show template alignment status only if no specific patterns specified
        if not file_patterns:
            self._show_template_alignment_summary()

        # Finally: print tracked-file summary (last)
        printIt("-" * 29, cStr(" Tracked File Status ", color.GREEN), "-" * 30)

        # If newTemplates directory is missing, inform user here (summary area)
        if not os.path.exists(self.new_templates_dir):
            printIt(
                "newTemplates directory missing — treating tracked files as unsynced",
                label.INFO,
            )

        printIt(f"Total tracked files: {total_files}")
        printIt(f"{cStr('Files in sync:', color.GREEN)} {ok_files}")
        if modified_files > 0:
            printIt(f"{cStr('Modified files:', color.YELLOW)} {modified_files}")
        if missing_files > 0:
            printIt(f"{cStr('Missing files:', color.RED)} {missing_files}")

    def _matches_any_pattern(self, file_path: str, file_info: dict, patterns: List[str]) -> bool:
        """Check if a file matches any of the given patterns"""
        # Get various ways to refer to this file
        filename = os.path.basename(file_path)
        name_without_ext = os.path.splitext(filename)[0]
        template_name = file_info.get("template", "")

        # Try to get relative path
        try:
            rel_path = os.path.relpath(file_path, self.project_root)
        except ValueError:
            rel_path = file_path

        for pattern in patterns:
            # Direct matches
            if (
                pattern in file_path
                or pattern in filename
                or pattern in rel_path
                or pattern in name_without_ext
                or pattern in template_name
            ):
                return True

            # Handle template name patterns (remove _template suffix)
            if pattern.endswith("_template"):
                base_pattern = pattern[:-9]  # Remove "_template"
                if base_pattern in filename or base_pattern in name_without_ext or base_pattern in rel_path:
                    return True

            # Handle adding _template to pattern
            pattern_with_template = pattern + "_template"
            if pattern_with_template in template_name:
                return True

            # Handle .py extension variants
            if not pattern.endswith(".py"):
                pattern_py = pattern + ".py"
                if pattern_py in filename or pattern_py in rel_path:
                    return True

        return False

    def _discover_untracked_files(self, verbose: bool = False) -> List[str]:
        """Discover files that exist but aren't tracked in genTempSyncData.json"""
        untracked = []
        excluded_files = []
        already_tracked_files = []

        # Get list of tracked files
        tracked_files = set()
        for file_path in self.sync_data.keys():
            if file_path != "fields" and file_path != "doNotTrack" and isinstance(self.sync_data[file_path], dict):
                # Normalize to absolute path
                if os.path.isabs(file_path):
                    tracked_files.add(file_path)
                else:
                    tracked_files.add(os.path.join(self.project_root, file_path))

        # Get doNotTrack list from sync data
        do_not_track = self.sync_data.get("doNotTrack", [])
        do_not_track_abs = set()
        do_not_track_patterns = []

        for file_pattern in do_not_track:
            # Check if it's a pattern (contains wildcards) or exact path
            if "*" in file_pattern or "?" in file_pattern:
                do_not_track_patterns.append(file_pattern)
            else:
                # Convert to absolute path if not already
                if os.path.isabs(file_pattern):
                    do_not_track_abs.add(file_pattern)
                else:
                    do_not_track_abs.add(os.path.join(self.project_root, file_pattern))

        # Directories to scan for potential template files
        # Include project root so top-level files (e.g., README.md) are discovered
        scan_dirs = [
            self.project_root,
            os.path.join(self.project_root, "tests"),
            os.path.join(self.project_root, "src"),
            os.path.join(self.project_root, ".github"),
        ]

        # File patterns to look for
        patterns = [
            "*.py",  # Python files
            "test_*.py",  # Test files
            "*.md",  # Markdown files
        ]

        # Files/directories to exclude
        exclude_patterns = [
            "__pycache__",
            "__init__.py",
            ".pyc",
            "env/",
            "venv/",
            ".git/",
            "build/",
            "dist/",
            ".egg-info",
        ]

        for scan_dir in scan_dirs:
            if not os.path.exists(scan_dir):
                continue

            for root, dirs, files in os.walk(scan_dir):
                # Filter out excluded directories
                dirs[:] = [d for d in dirs if not any(excl in d for excl in exclude_patterns)]

                for file in files:
                    file_path = os.path.join(root, file)

                    # Check if file is in doNotTrack list (exact match)
                    if file_path in do_not_track_abs:
                        if verbose:
                            excluded_files.append((file_path, "listed in doNotTrack"))
                        continue

                    # Check if file matches doNotTrack patterns
                    rel_file_path = os.path.relpath(file_path, self.project_root)
                    pattern_matched = False
                    matched_pattern = ""

                    for pattern in do_not_track_patterns:
                        # If pattern contains '/**', treat left side as a directory prefix
                        if "/**" in pattern:
                            prefix = pattern.split("/**", 1)[0]
                            if rel_file_path == prefix or rel_file_path.startswith(prefix + os.sep):
                                pattern_matched = True
                                matched_pattern = pattern
                                break

                        # Normalize common '**' variants to simpler fnmatch-friendly patterns
                        norm_variants = [pattern]
                        if "**/*" in pattern:
                            norm_variants.append(pattern.replace("**/*", "*"))
                        if "**" in pattern:
                            norm_variants.append(pattern.replace("**", "*"))

                        for p in norm_variants:
                            if fnmatch.fnmatch(rel_file_path, p) or fnmatch.fnmatch(file, p):
                                pattern_matched = True
                                matched_pattern = pattern
                                break

                        if pattern_matched:
                            break

                    if pattern_matched:
                        if verbose:
                            excluded_files.append(
                                (
                                    file_path,
                                    f"matches doNotTrack pattern: {matched_pattern}",
                                )
                            )
                        continue

                    # Skip excluded files
                    if any(excl in file for excl in exclude_patterns):
                        if verbose:
                            excluded_files.append(
                                (
                                    file_path,
                                    f"matches exclusion pattern: {[excl for excl in exclude_patterns if excl in file]}",
                                )
                            )
                        continue

                    # Check if file matches any of our desired patterns
                    pattern_matches = False
                    for pattern in patterns:
                        if fnmatch.fnmatch(file, pattern):
                            pattern_matches = True
                            break

                    if not pattern_matches:
                        if verbose:
                            excluded_files.append((file_path, f"does not match any pattern: {patterns}"))
                        continue

                    # Skip if already tracked
                    if file_path in tracked_files:
                        if verbose:
                            already_tracked_files.append(file_path)
                        continue

                    # Add to untracked list (avoid duplicates when scanning overlapping dirs)
                    if file_path not in untracked:
                        untracked.append(file_path)
        modified_files = self._discover_modified_files()
        if verbose:
            printIt(f"\n{cStr('File Discovery Report:', color.CYAN)}", label.INDENT)
            printIt(f"Scanned directories:", label.INDENT)
            for scan_dir in scan_dirs:
                printIt(f"  {scan_dir}", label.INDENT)
            printIt(f"Found {len(untracked)} untracked files", label.INDENT)
            printIt(
                f"Found {len(already_tracked_files)} already tracked files",
                label.INDENT,
            )
            printIt(f"Excluded {len(excluded_files)} files", label.INDENT)
            if len(modified_files) > 0:
                modified_files_str = cStr("Modified", color.YELLOW)
            else:
                modified_files_str = "Modified"

            printIt(f"{modified_files_str} {len(modified_files)} files", label.INDENT)

            if excluded_files:
                printIt(f"\n{cStr('Excluded Files:', color.YELLOW)}", label.INDENT)
                for file_path, reason in excluded_files[:10]:  # Show first 10
                    rel_path = os.path.relpath(file_path, self.project_root)
                    printIt(f"{rel_path} - {reason}", label.INDENT)
                if len(excluded_files) > 10:
                    printIt(f"... and {len(excluded_files) - 10} more", label.INDENT)

        return sorted(untracked)

    def _discover_modified_files(self) -> List[str]:
        """Discover files that are tracked but have been modified since last sync"""
        modified = []

        for file_path, file_info in self.sync_data.items():
            if file_path == "fields":
                continue

            if not isinstance(file_info, dict):
                continue

            # Check if file exists
            if os.path.exists(file_path):
                current_md5 = calculate_md5(file_path)
                stored_md5 = file_info.get("fileMD5", "")
                if current_md5 != stored_md5:
                    modified.append(file_path)

        return sorted(modified)

    def _find_files_by_keyword(self, keyword: str) -> List[str]:
        """Find all untracked files associated with a keyword (e.g., 'qt' finds test_qt.py, README_qt_instructions.md, etc.)"""
        associated_files = []

        # Get list of untracked files
        untracked_files = self._discover_untracked_files()

        # Also scan for other file types in the project root and common directories
        scan_dirs = [
            self.project_root,  # Root directory for README, config files
            os.path.join(self.project_root, "tests"),
            os.path.join(self.project_root, "src"),
        ]

        # Additional file extensions to look for
        extensions = [
            ".py",
            ".md",
            ".txt",
            ".json",
            ".yaml",
            ".yml",
            ".toml",
            ".cfg",
            ".ini",
        ]

        # Files/directories to exclude
        exclude_patterns = [
            "__pycache__",
            ".pyc",
            "env/",
            "venv/",
            ".git/",
            "build/",
            "dist/",
            ".egg-info",
            "node_modules/",
        ]

        all_candidate_files = set(untracked_files)  # Start with untracked Python files

        # Scan for additional file types
        for scan_dir in scan_dirs:
            if not os.path.exists(scan_dir):
                continue

            for root, dirs, files in os.walk(scan_dir):
                # Filter out excluded directories
                dirs[:] = [d for d in dirs if not any(excl in d for excl in exclude_patterns)]

                for file in files:
                    if file.startswith("."):  # Skip hidden files
                        continue

                    # Skip excluded files
                    if any(excl in file for excl in exclude_patterns):
                        continue

                    # Check if file has an extension we care about
                    file_ext = os.path.splitext(file)[1].lower()
                    if file_ext in extensions:
                        file_path = os.path.join(root, file)

                        # Skip if already tracked
                        rel_path = os.path.relpath(file_path, self.project_root)
                        if rel_path in self.sync_data:
                            continue

                        all_candidate_files.add(file_path)

        # Filter files that contain the keyword
        keyword_lower = keyword.lower()
        for file_path in all_candidate_files:
            filename = os.path.basename(file_path)
            filename_lower = filename.lower()

            # Check if keyword appears in filename
            if keyword_lower in filename_lower:
                # Additional checks for common patterns
                patterns_match = [
                    f"test_{keyword_lower}",  # test_qt.py
                    f"{keyword_lower}_test",  # qt_test.py
                    f"test{keyword_lower}",  # testqt.py
                    f"{keyword_lower}test",  # qttest.py
                    f"readme_{keyword_lower}",  # README_qt_instructions.md
                    f"{keyword_lower}_readme",  # qt_README.md
                    f"{keyword_lower}_",  # qt_something.py
                    f"_{keyword_lower}",  # something_qt.py
                    keyword_lower,  # qt.py
                ]

                # If any pattern matches, add to associated files
                if any(pattern in filename_lower for pattern in patterns_match):
                    associated_files.append(file_path)

        return sorted(associated_files)

    def _get_all_python_files(self) -> List[str]:
        """Get all Python files (tracked and untracked) in the project"""
        python_files = []

        # Get tracked Python files
        for file_path in self.sync_data.keys():
            if file_path != "fields" and isinstance(self.sync_data[file_path], dict):
                if file_path.endswith(".py") and os.path.exists(file_path):
                    python_files.append(file_path)

        # Get untracked Python files
        untracked_files = self._discover_untracked_files()
        for file_path in untracked_files:
            if file_path.endswith(".py"):
                python_files.append(file_path)

        return sorted(list(set(python_files)))  # Remove duplicates and sort

    def _check_black_available(self) -> bool:
        """Check if black is available in the system"""
        try:
            result = subprocess.run(
                ["black", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.returncode == 0
        except (
            subprocess.SubprocessError,
            FileNotFoundError,
            subprocess.TimeoutExpired,
        ):
            return False

    def _run_black_on_file(self, file_path: str) -> int:
        """Run black formatter on the specified file

        Returns:
            1 if successful, 0 otherwise
        """
        successful = 0
        if not os.path.exists(file_path):
            return successful

        if not self._check_black_available():
            printIt(
                "Black formatter not found. Please install black: pip install black",
                label.WARN,
            )
            return successful

        try:
            # Run black on individual file for better error reporting
            result = subprocess.run(
                ["black", "--line-length=120", file_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            rel_path = os.path.relpath(file_path, self.project_root)

            if result.returncode == 0:
                if result.stdout.strip():  # Black outputs when it reformats
                    printIt(f"Formatted: {rel_path}", label.INFO)
                    successful = 1
            else:
                printIt(
                    f"Black failed on {rel_path}: {result.stderr.strip()}",
                    label.WARN,
                )

        except subprocess.TimeoutExpired:
            rel_path = os.path.relpath(file_path, self.project_root)
            printIt(f"Black timeout on {rel_path}", label.WARN)
        except Exception as e:
            rel_path = os.path.relpath(file_path, self.project_root)
            printIt(f"Error running black on {rel_path}: {e}", label.WARN)

        return successful

    def _make_template_from_file(self, file_path: str, dry_run: bool = False) -> bool:
        """Create a new template file from the specified file"""
        if not os.path.exists(file_path):
            printIt(f"File not found: {file_path}", label.ERROR)
            return False

        # Make file_path relative to project root if it's absolute
        if os.path.isabs(file_path):
            try:
                file_path = os.path.relpath(file_path, self.project_root)
            except ValueError:
                # If file is on different drive, keep absolute path
                pass

        # Normalize path (remove leading './' and collapse separators)
        try:
            file_path = os.path.normpath(file_path)
        except Exception:
            pass

        # printIt(f"Creating template from file: {file_path}", label.INFO)

        # Create  template filename
        filename = os.path.basename(file_path)
        name_without_ext = os.path.splitext(filename)[0]
        template_name = f"{name_without_ext}_template"
        template_filename = f"{filename}"

        # Read the file content
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                file_content = f.read()
        except Exception as e:
            printIt(f"Error reading file {file_path}: {e}", label.ERROR)
            return False

        # Determine file type and generate appropriate template code
        file_ext = os.path.splitext(file_path)[1].lower()

        # For .md files, convert literal values to template placeholders
        if file_ext == ".md":
            file_content = self.convert_source_to_template(file_content)
            # if file_path == "README.md":
            #     printIt(f"file_content:\n{file_content}", label.DEBUG)
        # Create template file name - for non-Python files that generate Python templates, use .py extension
        if file_ext == ".json":
            # get filename without .json extension h
            # template_filename = os.path.basename(filename)  # keep .json extension
            template_filename = template_filename + "_template.json"

        else:
            # Other files get .py extension
            template_filename = f"{name_without_ext}_template.py"
            file_content = self.convert_source_to_template(file_content)

        if file_ext == ".json":
            try:
                # Validate JSON
                json.loads(file_content)
                # For JSON files, we'll use the raw content directly in template file
                template_code = file_content
            except json.JSONDecodeError as e:
                printIt(f"Invalid JSON in file {file_path}: {e}", label.ERROR)
                return False
        elif file_ext in [".py", ".md", ".txt"] or template_name.lower().endswith("template"):
            # Escape content for Python string embedding
            escaped_content = self._escape_string_for_template(file_content)
            # .md files should always use Template(dedent()) format
            if file_ext == ".md" or (
                "template" in template_name.lower() and template_name.lower().endswith("template")
            ):
                template_code = f'{template_name} = Template(dedent("""{escaped_content}"""))\n'
            else:
                template_code = f'{template_name} = dedent("""{escaped_content}""")\n'
        else:
            # Generic template for other file types
            escaped_content = self._escape_string_for_template(file_content)
            template_code = f'{template_name} = dedent("""{escaped_content}""")\n'

        # skip creating directory and template file if dry run
        if dry_run:
            return True

        # Determine the correct subdirectory for this template
        # First, check if we have tempFileName info from existing tracking
        temp_file_name = ""
        abs_file_path = os.path.abspath(file_path)
        # Prefer project-relative key lookups in sync_data. Keys may be stored as
        # project-relative (e.g., 'src/pi/...') or absolute. Try both.
        try:
            rel_key = os.path.relpath(abs_file_path, self.project_root)
        except Exception:
            rel_key = file_path

        if rel_key in self.sync_data and isinstance(self.sync_data[rel_key], dict):
            temp_file_name = self.sync_data[rel_key].get("tempFileName", "")
        elif file_path in self.sync_data and isinstance(self.sync_data[file_path], dict):
            temp_file_name = self.sync_data[file_path].get("tempFileName", "")
        elif abs_file_path in self.sync_data and isinstance(self.sync_data[abs_file_path], dict):
            temp_file_name = self.sync_data[abs_file_path].get("tempFileName", "")

        template_subdir = self._get_template_subdirectory(file_path, temp_file_name)

        # Create the template file path with subdirectory
        if template_subdir:
            template_dir = os.path.join(self.new_templates_dir, template_subdir)
            new_template_path = os.path.join(template_dir, template_filename)
        else:
            new_template_path = os.path.join(self.new_templates_dir, template_filename)

        # Ensure the newTemplates directory and subdirectory exist
        if template_subdir:
            template_dir = os.path.join(self.new_templates_dir, template_subdir)
            os.makedirs(template_dir, exist_ok=True)
        else:
            os.makedirs(self.new_templates_dir, exist_ok=True)

        # Create template file content based on file type
        if file_ext == ".json":
            new_template_path = new_template_path.replace(".json_template.json", "_template.json")
            # For JSON files, just write the template code without Python headers
            template_file_content = template_code
        else:
            # For other files, create a full Python template file structure
            imports_needed = []
            if "dedent(" in template_code:
                imports_needed.append("from textwrap import dedent")
            if "Template(" in template_code:
                imports_needed.append("from string import Template")

            import_lines = "\n".join(imports_needed) if imports_needed else ""

            template_file_content = f"""#!/usr/bin/python
# -*- coding: utf-8 -*-
{import_lines}

{template_code}
"""

        try:
            with open(new_template_path, "w", encoding="utf-8") as f:
                f.write(template_file_content)
            printIt(
                cStr(os.path.relpath(new_template_path, self.project_root), color.YELLOW),
                label.SAVED,
            )

            return True
        except Exception as e:
            printIt(f"Error writing template file: {e}", label.ERROR)
            return False

    def add_file_to_sync_data(self, file_path: str):
        """Add a new file to the sync data tracking"""
        if not os.path.exists(file_path):
            printIt(f"File not found: {file_path}", label.ERROR)
            return

        # Make file_path relative to project root if it's absolute
        if os.path.isabs(file_path):
            try:
                file_path = os.path.relpath(file_path, self.project_root)
            except ValueError:
                # If file is on different drive, keep absolute path
                pass

        # Defensive: do not add entries that match doNotTrack
        try:
            if self._is_do_not_track(file_path):
                try:
                    rel = os.path.relpath(file_path, self.project_root)
                except Exception:
                    rel = file_path
                printIt(f"Skipping tracking for {rel} (matches doNotTrack)", label.INFO)
                return
        except Exception:
            # If matching fails, continue and attempt to add (fail-safe)
            pass

        # Create template filename
        filename = os.path.basename(file_path)
        name_without_ext = os.path.splitext(filename)[0]
        template_name = f"{name_without_ext}_template"

        # Determine the correct template filename with extension
        file_ext = os.path.splitext(file_path)[1].lower()
        if file_ext == ".json":
            template_filename = f"{name_without_ext}_template.json"
        else:
            template_filename = f"{name_without_ext}_template.py"

        # Determine template subdirectory (logical location under package)
        template_subdir = self._get_fallback_subdirectory(file_path)

        # Create template file name under src/<pkg>/templates/<pkg>/...
        try:
            pkg_name = self.sync_data.get("fields", {}).get("name", "pi")
        except Exception:
            pkg_name = "pi"

        # If source file is under src/<pkg_name>/... preserve its relative directory under templates/<pkg_name>/
        rel_path = file_path
        if rel_path.startswith(os.path.join("src", pkg_name) + os.sep):
            rel_in_pkg = rel_path[len(os.path.join("src", pkg_name) + os.sep) :]
            dest_rel_dir = os.path.dirname(rel_in_pkg)
            desired_rel = os.path.normpath(os.path.join(dest_rel_dir, template_filename))
        else:
            # For files elsewhere (e.g., tests directory moved), place under tests or same relative location
            if rel_path.startswith("tests" + os.sep) or os.sep + "tests" + os.sep in rel_path:
                desired_rel = os.path.normpath(os.path.join("tests", template_filename))
            elif rel_path.startswith("src" + os.sep):
                # remove leading 'src/' and use the remainder's directory
                rel_after_src = rel_path[len("src" + os.sep) :]
                desired_rel = os.path.normpath(os.path.join(os.path.dirname(rel_after_src), template_filename))
            else:
                desired_rel = template_filename

        # Build tempFileName under templates/<pkg_name>/<desired_rel>
        temp_file_name = os.path.normpath(os.path.join("src", pkg_name, "templates", pkg_name, desired_rel))

        # Calculate MD5
        file_md5 = calculate_md5(file_path)

        # Add to sync data
        entry: Dict[str, Any] = {
            "fileMD5": file_md5,
            "template": template_name,
            "tempFileName": temp_file_name,
        }

        # Try to compute tempMD5 from available template locations:
        # 1) newTemplates (where newly created templates are written)
        # 2) original template path (origialTemplatePath + temp_file_name)
        try:
            # Attempt to compute tempMD5 from likely template locations. If not
            # found or unreadable, use MD5 of empty string as a placeholder so
            # the field is always present.
            temp_md5 = ""
            # candidate 1: newTemplates location (try to preserve relative path under templates)
            cand1 = os.path.join(self.new_templates_dir, temp_file_name)
            if os.path.exists(cand1):
                temp_md5 = calculate_md5(cand1)
            else:
                # candidate 2: original template path (absolute or relative)
                cand2 = temp_file_name
                if not os.path.isabs(cand2):
                    cand2 = os.path.join(self.project_root, temp_file_name)
                if os.path.exists(cand2):
                    temp_md5 = calculate_md5(cand2)

            if not temp_md5:
                # Placeholder: MD5 of empty string
                temp_md5 = hashlib.md5(b"").hexdigest()

            entry["tempMD5"] = temp_md5
        except Exception:
            # On unexpected error, still ensure placeholder is set
            entry["tempMD5"] = hashlib.md5(b"").hexdigest()

        self.sync_data[file_path] = entry

        self._save_sync_data()

    def track_template(self):
        """Track a file for template synchronization"""
        import glob

        args = self.args if hasattr(self, "args") else None
        if not args:
            printIt("No arguments provided for track action", label.ERROR)
            return

        theArgs = args.arguments
        theArgs, optArgs = split_args(theArgs, ["track"])

        if not theArgs:
            printIt("No file specified for 'track' action", label.ERROR)
            return

        for arg in theArgs:
            # Support a special keyword to track every currently untracked file
            if arg.lower() in (
                "allut",
                "all-untracked",
                "all_untracked",
                "alluntracked",
            ):
                # Discover untracked files (this function already applies doNotTrack exclusions)
                untracked_files = self._discover_untracked_files(verbose=False)

                if not untracked_files:
                    printIt("No untracked files found", label.INFO)
                    continue

                printIt(f"Found {len(untracked_files)} untracked files:", label.INFO)
                for f in untracked_files:
                    rel = os.path.relpath(f, self.project_root)
                    printIt(f"  {cStr(rel, color.CYAN)}", label.INFO)

                # Confirm unless running non-interactive/defaults mode
                if not self.non_interactive:
                    try:
                        resp = (
                            safe_input(
                                f"\nTrack all {len(untracked_files)} files? (y/N): ",
                                default=None,
                            )
                            .strip()
                            .lower()
                        )
                        if not resp or resp[0] != "y":
                            printIt("Cancelled tracking untracked files", label.WARN)
                            continue
                    except (KeyboardInterrupt, EOFError):
                        # _safe_input already exits on interrupt; keep fallback just in case
                        printIt("\nCancelled tracking untracked files", label.WARN)
                        continue

                # Track each untracked file (skip directories)
                success_count = 0
                failed_count = 0
                for f in untracked_files:
                    if os.path.isdir(f):
                        continue

                    # Skip files that match doNotTrack (defensive check in case discovery missed a pattern)
                    if self._is_do_not_track(f):
                        rel = os.path.relpath(f, self.project_root)
                        printIt(f"Skipping (doNotTrack): {rel}", label.INFO)
                        continue

                    # Add to tracking
                    success = self._make_template_from_file(f, True)  # dry_run to avoid creating template file
                    rel = os.path.relpath(f, self.project_root)
                    if success:
                        try:
                            # store as project-relative path
                            self.add_file_to_sync_data(rel)
                            # Mark as needing template generation by clearing stored fileMD5
                            try:
                                if rel in self.sync_data and isinstance(self.sync_data[rel], dict):
                                    self.sync_data[rel]["fileMD5"] = ""
                                    self._save_sync_data()
                            except Exception:
                                pass
                            printIt(cStr(rel, color.YELLOW), label.TRACKED)
                            success_count += 1
                        except Exception as e:
                            printIt(f"Failed to add to sync data: {rel} — {e}", label.ERROR)
                            failed_count += 1
                    else:
                        printIt(f"Failed to create template for: {rel}", label.ERROR)
                        failed_count += 1

                if success_count > 0:
                    # add_file_to_sync_data already saves per-file, but ensure final save
                    try:
                        self._save_sync_data()
                    except Exception:
                        pass

                printIt(
                    f"Track allUT results: {success_count} tracked, {failed_count} failed, {len(untracked_files)-success_count-failed_count} skipped",
                    label.INFO,
                )
                continue
            # Check if arg contains glob patterns (* ? [ ])
            has_glob_chars = any(char in arg for char in ["*", "?", "[", "]"])

            if has_glob_chars:
                # Handle as glob pattern
                printIt(f"Expanding glob pattern: {arg}", label.INFO)

                # Use glob.glob with recursive=True for ** patterns
                matched_files = glob.glob(arg, recursive=True)

                if not matched_files:
                    printIt(f"No files matched pattern: {arg}", label.WARN)
                    continue

                printIt(
                    f"Found {len(matched_files)} files matching pattern '{arg}':",
                    label.INFO,
                )

                # Show files that would be tracked
                for file_path in matched_files:
                    rel_path = os.path.relpath(file_path, self.project_root) if os.path.isabs(file_path) else file_path
                    status = "already tracked" if rel_path in self.sync_data else "new"
                    printIt(f"  {cStr(rel_path, color.CYAN)} ({status})", label.TRACKED)

                # Ask for confirmation to track and make templates
                try:
                    response = (
                        safe_input(
                            f"\nTrack all {len(matched_files)} files? (y/N): ",
                            default=None,
                        )
                        .strip()
                        .lower()
                    )
                    if not response or response[0] != "y":
                        printIt(f"Cancelled tracking files for pattern '{arg}'", label.WARN)
                        continue
                except (KeyboardInterrupt, EOFError):
                    # _safe_input exits on interrupt; keep fallback in case
                    printIt(f"\nCancelled tracking files for pattern '{arg}'", label.WARN)
                    continue

                # Track all matched files
                success_count = 0
                already_tracked_count = 0
                for file_path in matched_files:
                    # Skip directories
                    if os.path.isdir(file_path):
                        continue

                    rel_path = os.path.relpath(file_path, self.project_root) if os.path.isabs(file_path) else file_path

                    # Check if already tracked
                    if rel_path in self.sync_data:
                        already_tracked_count += 1
                        continue

                    # Remove from doNotTrack list if it exists there
                    if "doNotTrack" in self.sync_data and rel_path in self.sync_data["doNotTrack"]:
                        self.sync_data["doNotTrack"].remove(rel_path)
                        printIt(f"Removed from doNotTrack list: {rel_path}", label.INFO)

                    # Add to tracking
                    success = self._make_template_from_file(
                        file_path, True
                    )  # use dry_run to avoid creating template file
                    if success:
                        self.add_file_to_sync_data(file_path)
                        # Ensure sync picks this up immediately by clearing stored fileMD5
                        try:
                            if rel_path in self.sync_data and isinstance(self.sync_data[rel_path], dict):
                                self.sync_data[rel_path]["fileMD5"] = ""
                                self._save_sync_data()
                        except Exception:
                            pass
                        printIt(f" Successfully started tracking: {rel_path}", label.INFO)
                        success_count += 1
                    else:
                        printIt(f"Failed to create template for: {rel_path}", label.ERROR)

                if success_count > 0 or already_tracked_count > 0:
                    msg = f"Pattern '{arg}' results: {success_count} newly tracked"
                    if already_tracked_count > 0:
                        msg += f", {already_tracked_count} already tracked"
                    printIt(msg, label.INFO)

            elif os.path.exists(arg):
                # Handle as existing file path
                rel_path = os.path.relpath(arg, self.project_root) if os.path.isabs(arg) else arg
                if rel_path in self.sync_data:
                    printIt(f"File already tracked: {rel_path}", label.WARN)
                    continue

                # Remove from doNotTrack list if it exists there
                if "doNotTrack" in self.sync_data and rel_path in self.sync_data["doNotTrack"]:
                    self.sync_data["doNotTrack"].remove(rel_path)
                    printIt(f"Removed from doNotTrack list: {rel_path}", label.INFO)

                # Add to tracking
                success = self._make_template_from_file(arg, True)  # use dry_run to avoid creating template file
                if success:
                    self.add_file_to_sync_data(arg)
                    # Clear stored fileMD5 so sync will create template on next sync
                    try:
                        if rel_path in self.sync_data and isinstance(self.sync_data[rel_path], dict):
                            self.sync_data[rel_path]["fileMD5"] = ""
                            self._save_sync_data()
                    except Exception:
                        pass
                    printIt(f" Successfully started tracking: {rel_path}", label.INFO)
                else:
                    printIt(f"Failed to create template for: {rel_path}", label.ERROR)
            else:
                # Handle as keyword - find associated files
                associated_files = self._find_files_by_keyword(arg)

                if not associated_files:
                    printIt(
                        f"No files found associated with keyword '{arg}' and file '{arg}' does not exist",
                        label.WARN,
                    )
                    continue

                printIt(
                    f"Found {len(associated_files)} files associated with '{arg}':",
                    label.INFO,
                )

                # Show files that would be tracked and ask for confirmation
                for file_path in associated_files:
                    rel_path = os.path.relpath(file_path, self.project_root)
                    printIt(f"  {cStr(rel_path, color.CYAN)}", label.INFO)

                # Ask for confirmation to track and make templates
                try:
                    response = (
                        safe_input(
                            f"\nTrack all {len(associated_files)} files? (y/N): ",
                            default=None,
                        )
                        .strip()
                        .lower()
                    )
                    if not response or response[0] != "y":
                        printIt(f"Cancelled tracking files for '{arg}'", label.WARN)
                        continue
                except (KeyboardInterrupt, EOFError):
                    # _safe_input exits on interrupt; keep fallback in case
                    printIt(f"\nCancelled tracking files for '{arg}'", label.WARN)
                    continue

                # Track all associated files
                success_count = 0
                for file_path in associated_files:
                    rel_path = os.path.relpath(file_path, self.project_root)

                    # Check if already tracked
                    if rel_path in self.sync_data:
                        printIt(f"File already tracked: {rel_path}", label.WARN)
                        continue

                    # Add to tracking
                    success = self._make_template_from_file(
                        file_path, True
                    )  # use dry_run to avoid creating template file
                    if success:
                        self.add_file_to_sync_data(file_path)
                        # Clear stored fileMD5 so sync will create template on next sync
                        try:
                            if rel_path in self.sync_data and isinstance(self.sync_data[rel_path], dict):
                                self.sync_data[rel_path]["fileMD5"] = ""
                                self._save_sync_data()
                        except Exception:
                            pass
                        printIt(f" Successfully started tracking: {rel_path}", label.INFO)
                        success_count += 1
                    else:
                        printIt(f"Failed to create template for: {rel_path}", label.ERROR)

                if success_count > 0:
                    printIt(
                        f"Successfully tracked {success_count}/{len(associated_files)} files for '{arg}'",
                        label.INFO,
                    )

    def untrack_template(self):
        """Remove a file from template synchronization tracking"""
        args = self.args if hasattr(self, "args") else None
        if not args:
            printIt("No arguments provided for untrack action", label.ERROR)
            return

        theArgs = args.arguments
        theArgs, optArgs = split_args(theArgs, ["untrack"])

        if not theArgs:
            printIt("No file specified for 'untrack' action", label.ERROR)
            return

        for arg in theArgs:
            # Convert to relative path for consistency
            rel_path = os.path.relpath(arg, self.project_root) if os.path.isabs(arg) else arg

            # Check if file is currently tracked
            if rel_path not in self.sync_data:
                # Check if it's in the doNotTrack list
                if "doNotTrack" in self.sync_data and rel_path in self.sync_data["doNotTrack"]:
                    self.sync_data["doNotTrack"].remove(rel_path)
                    self._save_sync_data()
                    printIt(f"Removed from doNotTrack list: {rel_path}", label.INFO)
                    continue

                # Try to find by template name or partial match
                found_key = None
                for key in self.sync_data.keys():
                    if key in ["fields", "doNotTrack"]:
                        continue
                    # Check if basename matches
                    if os.path.basename(key) == os.path.basename(rel_path):
                        found_key = key
                        break
                    # Check if it's a template name match
                    if key.endswith(arg) or arg.endswith(os.path.basename(key)):
                        found_key = key
                        break

                if not found_key:
                    printIt(
                        f"File not currently tracked or in doNotTrack list: {rel_path}",
                        label.WARN,
                    )
                    continue
                rel_path = found_key

            # Remove from tracking
            file_info = self.sync_data[rel_path]
            del self.sync_data[rel_path]

            # Also try to remove the template file if it exists
            if "tempFileName" in file_info:
                template_path = os.path.join(self.new_templates_dir, os.path.basename(file_info["tempFileName"]))
                if os.path.exists(template_path):
                    try:
                        os.remove(template_path)
                        printIt(
                            f"Removed template file: {os.path.basename(template_path)}",
                            label.INFO,
                        )
                    except Exception as e:
                        printIt(
                            f"Could not remove template file {template_path}: {e}",
                            label.WARN,
                        )

            self._save_sync_data()
            printIt(f"Successfully stopped tracking: {rel_path}", label.INFO)

    def notrack_file(self):
        """Add files to the doNotTrack list to exclude them from tracking consideration"""
        args = self.args if hasattr(self, "args") else None
        if not args:
            printIt("No arguments provided for notrack action", label.ERROR)
            return

        theArgs = args.arguments
        theArgs, optArgs = split_args(theArgs, ["notrack"])

        if not theArgs:
            printIt("No file specified for 'notrack' action", label.ERROR)
            return

        # Ensure doNotTrack list exists in sync_data
        if "doNotTrack" not in self.sync_data:
            self.sync_data["doNotTrack"] = []

        for arg in theArgs:
            # Convert to relative path for consistency
            rel_path = os.path.relpath(arg, self.project_root) if os.path.isabs(arg) else arg

            # Check if already in doNotTrack list
            if rel_path in self.sync_data["doNotTrack"]:
                printIt(f"File already in doNotTrack list: {rel_path}", label.WARN)
                continue

            # Check if currently tracked - if so, warn user
            if rel_path in self.sync_data:
                printIt(
                    f"Warning: File '{rel_path}' is currently being tracked. Use 'untrack' first if you want to stop tracking it.",
                    label.WARN,
                )
                continue

            # Add to doNotTrack list
            self.sync_data["doNotTrack"].append(rel_path)
            printIt(f"Added to doNotTrack list: {rel_path}", label.INFO)

        # Save the updated sync data
        self._save_sync_data()

    def _get_all_files_in_directory(self, directory: str) -> List[str]:
        """Get a list of all files in the specified directory and its subdirectories"""
        file_list = []
        for root, dirs, files in os.walk(directory):
            for file in files:
                file_path = os.path.join(root, file)
                file_list.append(file_path)
        return file_list

    def transfer_templates(self, template_rel_path: Optional[str] = None):
        """Transfer templates from newTemplates to origialTemplatePath directory.

        This is a simplified version that copies all templates without checking
        for matches or asking for confirmation.
        """
        printIt(f"template_rel_path: {template_rel_path}", label.DEBUG)

        # Build list of candidate files to transfer
        newtemplates_files = []
        candidate_new_templates_dir = self.new_templates_dir
        candidate_package_name = self.package_name

        if template_rel_path:
            # check if template_rel_path is a direct file in new_templates_dir
            if os.path.isabs(template_rel_path) and os.path.exists(template_rel_path):
                if not template_rel_path.startswith(self.new_templates_dir):
                    if os.path.isfile(template_rel_path):
                        newtemplates_files = [template_rel_path]
                    else:
                        if template_rel_path.endswith("newTemplates"):
                            candidate_new_templates_dir = template_rel_path
                            candidate_package_name = os.path.basename(os.path.dirname(template_rel_path))
                        else:
                            candidate_package_name = os.path.basename(template_rel_path)
                            candidate_new_templates_dir = os.path.join(template_rel_path, "newTemplates")

            printIt(f"candidate_new_templates_dir: {candidate_new_templates_dir}", label.DEBUG)
            printIt(f"candidate_package_name: {candidate_package_name}", label.DEBUG)

            if candidate_new_templates_dir:
                for f in self._get_all_files_in_directory(candidate_new_templates_dir):
                    newtemplates_files.append(f)

            # tpl = template_rel_path.lstrip("./")
            # candidate = os.path.join(self.new_templates_dir, tpl)
            # newtemplates_files: List[str] = []
            # printIt(f"candidate: {candidate}", label.DEBUG)
            # if os.path.exists(candidate) and os.path.isfile(candidate):
            #     newtemplates_files = [candidate]
            # else:
            #     chkExternalNewTemplates = os.path.join(template_rel_path,"newTemplates")
            #     if os.path.exists(chkExternalNewTemplates) and os.path.isfile(chkExternalNewTemplates):
            #         newtemplates_files = [chkExternalNewTemplates]
            #     for f in self._get_all_files_in_directory(self.new_templates_dir):
            #         rel = os.path.relpath(f, self.new_templates_dir)
            #         if rel == tpl or rel.endswith(tpl) or os.path.basename(f) == os.path.basename(tpl):
            #             newtemplates_files.append(f)

            if not newtemplates_files:
                printIt(
                    f"Template file not found in newTemplates: {template_rel_path}",
                    label.ERROR,
                )
                return
        else:
            newtemplates_files = self._get_all_files_in_directory(self.new_templates_dir)

            if not newtemplates_files:
                printIt("No templates found to transfer", label.WARN)
                return

        # Copy files
        copy_count = 0
        printIt(f"{candidate_package_name} == {self.package_name}", label.INFO)
        for source_file_name in newtemplates_files:

            if candidate_package_name == self.package_name:

                rel_path = os.path.relpath(source_file_name, self.new_templates_dir)
                # Preserve logical layout but avoid duplicating a leading package-name
                # If rel_path begins with the package name (e.g., 'pi/...') and
                # dest_base already targets the templates directory, strip that prefix
                try:
                    pkg_name = self.sync_data.get("fields", {}).get("name", self.package_name)
                except Exception:
                    pkg_name = self.package_name
                if rel_path.startswith(pkg_name + os.sep):
                    rel_to_copy = rel_path[len(pkg_name) + 1 :]
                else:
                    rel_to_copy = rel_path

                dest_file_name = os.path.join(self.packageTemplatePath, rel_to_copy)
                dest_dir = os.path.dirname(dest_file_name)

            else:
                # Determine relative path within newTemplates
                rel_path = os.path.relpath(source_file_name, candidate_new_templates_dir)
                rel_path = rel_path.replace(candidate_package_name + "/", "")  # Normalize for Windows paths
                # printIt("rel_path", rel_path, label.DEBUG)

                # Build destination file path
                dest_file_name = os.path.join(self.packageTemplatePath, rel_path)
                dest_dir = os.path.dirname(dest_file_name)

            # Ensure destination directory exists
            os.makedirs(dest_dir, exist_ok=True)

            try:
                # If destination exists and content is identical, skip copying
                if os.path.exists(dest_file_name):
                    try:
                        # printIt("srce", source_file_name, label.DEBUG)
                        # printIt("dest", dest_file_name, label.DEBUG)
                        src_md5 = calculate_md5(source_file_name)
                        dst_md5 = calculate_md5(dest_file_name)
                        if src_md5 == dst_md5:
                            # already identical - skip
                            printIt(os.path.join(self.package_name, rel_path), label.SAME)
                            continue
                    except Exception:
                        # If MD5 calculation fails for any reason, fall back to copying
                        pass

                # printIt("srce", source_file_name, label.DEBUG)
                # printIt("dest", dest_file_name, label.DEBUG)
                shutil.copy2(source_file_name, dest_file_name)
                printIt(
                    f"Transferred: {cStr(os.path.join(candidate_package_name, rel_path), color.YELLOW)} To: {cStr(os.path.join(self.package_name, rel_path), color.YELLOW)}",
                    label.COPYED,
                )
                copy_count += 1
                # printIt(
                #     f"Transferred: {cStr(rel_path, color.YELLOW)}\n    from: {source_file_name}\n      to: {dest_file_name}",
                #     label.SAVED,
                # )
            except Exception as e:
                printIt(
                    f"Failed to transfer {rel_path} from {source_file_name} to {dest_file_name}: {e}",
                    label.ERROR,
                )
        printIt(f"Total templates transferred: {copy_count}", label.INFO)
        exit(0)

    def check_template_alignment(self):
        """Check and report templates that are misaligned between newTemplates and original template path"""
        # Determine the pi templates directory relative to project root
        cmd2packs_templates_dir = os.path.join(
            self.project_root, "src", self.package_name, "templates", self.package_name
        )
        # src/piCoding/templates/piCoding
        package_name = self.sync_data.get("fields", {}).get("name", "pi")

        if not os.path.exists(cmd2packs_templates_dir):
            printIt(
                f"Cmd2packs templates directory not found: {cmd2packs_templates_dir}",
                label.ERROR,
            )
            return

        if not os.path.exists(self.new_templates_dir):
            printIt(
                f"New templates directory not found: {self.new_templates_dir}",
                label.ERROR,
            )
            return

        misaligned_files = []

        # Files/directories to exclude from comparison
        exclude_patterns = [
            "__pycache__",
            ".pyc",
            ".pyo",
            ".DS_Store",
            "Thumbs.db",
            ".git/",  # Make more specific to avoid matching .github
            ".gitignore",
            ".pytest_cache*",
            "__init__.py",
        ]

        # Get all template files from both directories
        cmd2packs_files = []
        new_template_files = []

        # Filter pi files
        for file_path in self._get_all_files_in_directory(cmd2packs_templates_dir):
            rel_path = os.path.relpath(file_path, cmd2packs_templates_dir)
            if not any(excl in rel_path for excl in exclude_patterns):
                cmd2packs_files.append(file_path)

        # Filter new template files
        for file_path in self._get_all_files_in_directory(self.new_templates_dir):
            rel_path = os.path.relpath(file_path, self.new_templates_dir)
            if not any(excl in rel_path for excl in exclude_patterns):
                new_template_files.append(file_path)

        # Create dictionaries for easier lookup by relative path
        cmd2packs_dict = {}
        new_template_dict = {}

        for file_path in cmd2packs_files:
            rel_path = os.path.relpath(file_path, cmd2packs_templates_dir)
            # If templates are nested under a package-name subdir (e.g., 'pi/...'),
            # normalize keys by stripping that leading package segment so comparisons
            # are made on the logical template path without the package prefix.
            if rel_path.startswith(package_name + os.sep):
                rel_path = rel_path[len(package_name) + 1 :]
            cmd2packs_dict[rel_path] = file_path

        for file_path in new_template_files:
            rel_path = os.path.relpath(file_path, self.new_templates_dir)
            # If newTemplates contains a package-name prefix (e.g., 'pi/...'),
            # normalize by stripping that prefix so keys match cmd2packs_dict entries.
            if rel_path.startswith(package_name + os.sep):
                rel_path = rel_path[len(package_name) + 1 :]
            new_template_dict[rel_path] = file_path

        # Update tempMD5 for tracked files that have corresponding pi templates
        for source_file_path, file_info in self.sync_data.items():
            if source_file_path in [
                "fields",
                "doNotTrack",
                "tempMD5",
            ] or not isinstance(file_info, dict):
                continue

            # Get the template filename from tempFileName field
            temp_file_name = file_info.get("tempFileName", "")
            if temp_file_name and "src/pi/templates" in temp_file_name:
                # Normalize using project_root templates prefix
                templates_prefix = os.path.join(self.project_root, "src", "pi", "templates")
                try:
                    cmd2packs_rel_path = os.path.relpath(temp_file_name, templates_prefix)
                except Exception:
                    # Fallback to simple split if relpath fails
                    cmd2packs_rel_path = temp_file_name.split("src/pi/templates/", 1)[-1]

                # Strip package_name prefix if present
                if cmd2packs_rel_path.startswith(package_name + os.sep):
                    cmd2packs_rel_path = cmd2packs_rel_path[len(package_name) + 1 :]

                # Check if this template file exists in pi
                if cmd2packs_rel_path in cmd2packs_dict:
                    cmd2packs_file = cmd2packs_dict[cmd2packs_rel_path]
                    cmd2packs_md5 = calculate_md5(cmd2packs_file)

                    # Update the tempMD5 field in this source file's entry
                    self.sync_data[source_file_path]["tempMD5"] = cmd2packs_md5

        # Check files that exist in both directories
        for rel_path in cmd2packs_dict.keys():
            cmd2packs_file = cmd2packs_dict[rel_path]
            new_template_file = new_template_dict.get(rel_path)

            if new_template_file:
                # Calculate MD5s
                cmd2packs_md5 = calculate_md5(cmd2packs_file)
                new_template_md5 = calculate_md5(new_template_file)

                # Check if files are misaligned
                if cmd2packs_md5 != new_template_md5:
                    try:
                        import datetime

                        cmd_mod_time = os.path.getmtime(cmd2packs_file)
                        new_mod_time = os.path.getmtime(new_template_file)
                        cmd_mod_str = datetime.datetime.fromtimestamp(cmd_mod_time).strftime("%Y-%m-%d %H:%M")
                        new_mod_str = datetime.datetime.fromtimestamp(new_mod_time).strftime("%Y-%m-%d %H:%M")

                        status = "DIFFERENT"
                        if cmd_mod_time > new_mod_time:
                            status = "CMDPKG NEWER"
                        elif new_mod_time > cmd_mod_time:
                            status = "NEWTMPL NEWER"

                        misaligned_files.append((rel_path, status, cmd_mod_str, new_mod_str))
                    except Exception:
                        misaligned_files.append((rel_path, "DIFFERENT", "unknown", "unknown"))

        # Check for files that exist only in one directory
        for rel_path in cmd2packs_dict.keys():
            if rel_path not in new_template_dict:
                try:
                    import datetime

                    cmd_mod_time = os.path.getmtime(cmd2packs_dict[rel_path])
                    cmd_mod_str = datetime.datetime.fromtimestamp(cmd_mod_time).strftime("%Y-%m-%d %H:%M")
                    misaligned_files.append((rel_path, "MISSING IN NEWTMPL", cmd_mod_str, "---"))
                except Exception:
                    misaligned_files.append((rel_path, "MISSING IN NEWTMPL", "unknown", "---"))

        for rel_path in new_template_dict.keys():
            if rel_path not in cmd2packs_dict:
                try:
                    import datetime

                    new_mod_time = os.path.getmtime(new_template_dict[rel_path])
                    new_mod_str = datetime.datetime.fromtimestamp(new_mod_time).strftime("%Y-%m-%d %H:%M")
                    misaligned_files.append((rel_path, "CMDTMPL NOTMPL", "---", new_mod_str))
                except Exception:
                    misaligned_files.append((rel_path, "CMDTMPL NOTMPL", "---", "unknown"))

        # Save updated sync data
        self._save_sync_data()

        # Display results in format similar to list_not_tracked_files
        misaligned_files.sort()

        theLable = cStr("Misaligned Templates", color.RED)
        printIt(f"{'-' * 10} {theLable} {'-' * (80-9-len(theLable))}")

        if not misaligned_files:
            printIt("  All templates are aligned", label.INFO)
            return

        printIt(
            f"  {'Template File':50} {'Status':15} {'CmdPkg':12} {'NewTmpl':12}",
            label.INFO,
        )
        printIt(f"  {'-' * 50} {'-' * 15} {'-' * 12} {'-' * 12}", label.INFO)

        for rel_path, status, cmd_time, new_time in misaligned_files:
            if status == "DIFFERENT":
                color_code = color.YELLOW
            elif "NEWER" in status:
                color_code = color.CYAN
            else:  # MISSING
                color_code = color.RED

            printIt(
                f"  {cStr(rel_path[:49], color_code):50} {status:15} {cmd_time:12} {new_time:12}",
                label.INFO,
            )

        printIt(f"     Total misaligned templates: {len(misaligned_files)}")

    def _show_template_alignment_summary(self):
        """Show a summary of template alignment status for status command"""
        # Use project-root-relative templates directory and normalize package prefix
        cmd2packs_templates_dir = os.path.join(self.project_root, "src", "pi", "templates")
        package_name = self.sync_data.get("fields", {}).get("name", "pi")

        if not os.path.exists(cmd2packs_templates_dir):
            return  # Silently skip if pi not available

        if not os.path.exists(self.new_templates_dir):
            return  # Silently skip if newTemplates not available

        # Files/directories to exclude from comparison
        exclude_patterns = [
            "__pycache__",
            ".pyc",
            ".pyo",
            ".DS_Store",
            "Thumbs.db",
            ".git/",  # Make more specific to avoid matching .github
            ".gitignore",
            ".pytest_cache*",
            "__init__.py",
        ]

        # Get all template files from both directories
        cmd2packs_files = []
        new_template_files = []

        # Filter pi files
        for file_path in self._get_all_files_in_directory(cmd2packs_templates_dir):
            rel_path = os.path.relpath(file_path, cmd2packs_templates_dir)
            if not any(excl in rel_path for excl in exclude_patterns):
                cmd2packs_files.append(file_path)

        # Filter new template files
        for file_path in self._get_all_files_in_directory(self.new_templates_dir):
            rel_path = os.path.relpath(file_path, self.new_templates_dir)
            if not any(excl in rel_path for excl in exclude_patterns):
                new_template_files.append(file_path)

        # Create dictionaries for easier lookup by relative path
        cmd2packs_dict = {}
        new_template_dict = {}

        for file_path in cmd2packs_files:
            rel_path = os.path.relpath(file_path, cmd2packs_templates_dir)
            if rel_path.startswith(package_name + os.sep):
                rel_path = rel_path[len(package_name) + 1 :]
            cmd2packs_dict[rel_path] = file_path

        for file_path in new_template_files:
            rel_path = os.path.relpath(file_path, self.new_templates_dir)
            # Normalize by stripping package-name prefix (if present) so keys match cmd2packs_dict
            if rel_path.startswith(package_name + os.sep):
                rel_path = rel_path[len(package_name) + 1 :]
            new_template_dict[rel_path] = file_path

        misaligned_count = 0
        aligned_count = 0

        # Check files that exist in both directories
        for rel_path in cmd2packs_dict.keys():
            cmd2packs_file = cmd2packs_dict[rel_path]
            new_template_file = new_template_dict.get(rel_path)

            if new_template_file:
                # Calculate MD5s
                cmd2packs_md5 = calculate_md5(cmd2packs_file)
                new_template_md5 = calculate_md5(new_template_file)

                # Check if files are misaligned
                if cmd2packs_md5 != new_template_md5:
                    misaligned_count += 1
                else:
                    aligned_count += 1

        # Count files that exist only in one directory
        missing_in_newtmpl = len([rel for rel in cmd2packs_dict.keys() if rel not in new_template_dict])
        missing_in_cmdpkg = len([rel for rel in new_template_dict.keys() if rel not in cmd2packs_dict])

        total_misaligned = misaligned_count + missing_in_newtmpl + missing_in_cmdpkg

        # Display summary
        printIt("-" * 28, cStr(" Template Alignment ", color.MAGENTA), "-" * 31)

        if total_misaligned == 0:
            printIt(f"{cStr('All templates aligned:', color.GREEN)} {aligned_count} files")
        else:
            printIt(f"Templates in sync: {aligned_count}")
            printIt(f"{cStr('Misaligned templates:', color.YELLOW)} {total_misaligned}")
            if misaligned_count > 0:
                printIt(f"Content differs: {misaligned_count}")
            if missing_in_newtmpl > 0:
                printIt(f"Missing in newTemplates: {missing_in_newtmpl}")
            if missing_in_cmdpkg > 0:
                printIt(f"Missing in pi: {missing_in_cmdpkg}")
            printIt(
                f"  Use {cStr('pi tmplMgt trans chkTmpl', color.GREEN)} for details",
                label.INDENT,
            )

    def list_all_files(self, directory_filter: Optional[str] = None):
        """List all files in the project directory"""
        self.list_tracked_files(directory_filter)
        self.list_untracked_files(directory_filter)
        self.list_not_tracked_files(directory_filter)
        self.list_new_files(directory_filter)

    def list_tracked_files(self, directory_filter: Optional[str] = None):
        """List all tracked files in a formatted style"""
        if not self.sync_data:
            printIt("No sync data available", label.ERROR)
            return

        tracked_files = []
        for file_path, file_info in self.sync_data.items():
            if file_path in ["fields", "doNotTrack"] or not isinstance(file_info, dict):
                continue

            # Convert absolute paths to relative
            if file_path.startswith("/"):
                rel_path = os.path.relpath(file_path, self.project_root)
            else:
                rel_path = file_path

            # Apply directory filter if specified
            if directory_filter:
                # Normalize paths for comparison
                rel_dir = os.path.dirname(rel_path)

                # Check if the file's directory matches the filter
                filter_match = False

                # Root level files when filter is ".", "", or "root"
                if directory_filter in [".", "", "root"]:
                    if rel_dir == "":
                        filter_match = True
                # Exact directory match
                elif rel_dir == directory_filter:
                    filter_match = True
                # Starts with filter (for subdirectories) - more precise check
                elif directory_filter != "." and (
                    rel_dir.startswith(directory_filter + "/") or rel_dir.startswith(directory_filter + "\\")
                ):
                    filter_match = True
                # Check if just the directory basename matches (e.g., "templates" matches "src/commands/templates")
                elif directory_filter != "." and os.path.basename(rel_dir) == directory_filter:
                    filter_match = True

                if not filter_match:
                    continue

            # Get file stats if file exists
            abs_path = file_path if os.path.isabs(file_path) else os.path.join(self.project_root, file_path)
            if os.path.exists(abs_path):
                try:
                    import datetime

                    mod_time = os.path.getmtime(abs_path)
                    mod_time_str = datetime.datetime.fromtimestamp(mod_time).strftime("%Y-%m-%d %H:%M")
                    tracked_files.append((rel_path, mod_time_str))
                except Exception:
                    tracked_files.append((rel_path, "unknown date"))
            else:
                tracked_files.append((rel_path, "MISSING"))

        tracked_files.sort()

        # Header with 80 col color formatting
        if directory_filter:
            theLable = cStr(f"Tracked Files in {directory_filter}", color.GREEN)
        else:
            theLable = cStr("Tracked Files", color.GREEN)
        printIt(f"{'-' * 80}")
        printIt(f"{'-' * 10} {theLable} {'-' * (80-3-len(theLable))}")
        printIt(f"{'-' * 80}")

        if not tracked_files and directory_filter:
            printIt(
                f"  No tracked files found matching filter: {directory_filter}",
                label.WARN,
            )
            return

        for file_path, mod_time_str in tracked_files:
            # Remove redundant directory portion from display when filtering
            display_path = file_path
            if directory_filter and directory_filter not in [".", "", "root"]:
                # If the path starts with the filter, remove that portion
                if file_path.startswith(directory_filter + "/") or file_path.startswith(directory_filter + "\\"):
                    display_path = file_path[len(directory_filter) + 1 :]  # +1 to remove the slash
                # If it's an exact directory match, show just the filename
                elif os.path.dirname(file_path) == directory_filter:
                    display_path = os.path.basename(file_path)

            format_specifier = 80 - 10 - len(label.TRACKED)
            printIt(
                f"{cStr(display_path, color.GREEN):{format_specifier}} {mod_time_str}",
                label.TRACKED,
            )

        filter_text = f" (filtered by {directory_filter})" if directory_filter else ""
        printIt(f"     Total tracked files{filter_text}: {len(tracked_files)}")

    def list_untracked_files(self, directory_filter: Optional[str] = None):
        """List files that could be tracked but aren't in formatted style"""
        untracked_files = self._discover_untracked_files(verbose=False)

        if not untracked_files:
            printIt("No untracked files found", label.INFO)
            return

        # Prepare file data with modification times
        file_data = []
        for file_path in untracked_files:
            rel_path = os.path.relpath(file_path, self.project_root)

            # Apply directory filter if specified
            if directory_filter:
                # Normalize paths for comparison
                rel_dir = os.path.dirname(rel_path)

                # Check if the file's directory matches the filter
                filter_match = False

                # Root level files when filter is ".", "", or "root"
                if directory_filter in [".", "", "root"]:
                    if rel_dir == "":
                        filter_match = True
                # Exact directory match
                elif rel_dir == directory_filter:
                    filter_match = True
                # Starts with filter (for subdirectories) - more precise check
                elif directory_filter != "." and (
                    rel_dir.startswith(directory_filter + "/") or rel_dir.startswith(directory_filter + "\\")
                ):
                    filter_match = True
                # Check if just the directory basename matches (e.g., "templates" matches "src/commands/templates")
                elif directory_filter != "." and os.path.basename(rel_dir) == directory_filter:
                    filter_match = True

                if not filter_match:
                    continue

            try:
                import datetime

                mod_time = os.path.getmtime(file_path)
                mod_time_str = datetime.datetime.fromtimestamp(mod_time).strftime("%Y-%m-%d %H:%M")
                file_data.append((rel_path, mod_time_str))
            except Exception:
                file_data.append((rel_path, "unknown date"))

        file_data.sort()

        # Header with 80 col color formatting

        if directory_filter:
            theLable = cStr(f"Untracked Files in {directory_filter}", color.CYAN)
        else:
            theLable = cStr("Untracked Files", color.CYAN)
        printIt(f"{'-' * 80}")
        printIt(f"{'-' * 10} {theLable} {'-' * (80-3-len(theLable))}")
        printIt(f"{'-' * 80}")

        if not file_data and directory_filter:
            printIt(
                f"  No untracked files found matching filter: {directory_filter}",
                label.WARN,
            )
            return

        for file_path, mod_time_str in file_data:
            # Remove redundant directory portion from display when filtering
            display_path = file_path
            if directory_filter and directory_filter not in [".", "", "root"]:
                # If the path starts with the filter, remove that portion
                if file_path.startswith(directory_filter + "/") or file_path.startswith(directory_filter + "\\"):
                    display_path = file_path[len(directory_filter) + 1 :]  # +1 to remove the slash
                # If it's an exact directory match, show just the filename
                elif os.path.dirname(file_path) == directory_filter:
                    display_path = os.path.basename(file_path)

            format_specifier = 80 - 10 - len(label.UNTRACKED)
            printIt(
                f"{cStr(display_path, color.CYAN):{format_specifier}} {mod_time_str}",
                label.UNTRACKED,
            )

        filter_text = f" (filtered by {directory_filter})" if directory_filter else ""
        printIt(f"     Total untracked files{filter_text}: {len(file_data)}")

    def list_not_tracked_files(self, directory_filter: Optional[str] = None):
        """List files in the doNotTrack list in formatted style"""
        do_not_track = self.sync_data.get("doNotTrack", [])

        if not do_not_track:
            printIt("No files in doNotTrack list", label.INFO)
            return

        # Prepare file data with modification times if files exist
        file_data = []
        for file_pattern in do_not_track:
            # Convert pattern to relative path for filtering
            if file_pattern.startswith("/"):
                rel_pattern = os.path.relpath(file_pattern, self.project_root)
            else:
                rel_pattern = file_pattern

            # Apply directory filter if specified
            if directory_filter:
                # Normalize paths for comparison
                rel_dir = os.path.dirname(rel_pattern)

                # Check if the file's directory matches the filter
                filter_match = False

                # Root level files when filter is ".", "", or "root"
                if directory_filter in [".", "", "root"]:
                    if rel_dir == "":
                        filter_match = True
                # Exact directory match
                elif rel_dir == directory_filter:
                    filter_match = True
                # Starts with filter (for subdirectories) - more precise check
                elif directory_filter != "." and (
                    rel_dir.startswith(directory_filter + "/") or rel_dir.startswith(directory_filter + "\\")
                ):
                    filter_match = True
                # Check if just the directory basename matches (e.g., "templates" matches "src/commands/templates")
                elif directory_filter != "." and os.path.basename(rel_dir) == directory_filter:
                    filter_match = True

                if not filter_match:
                    continue

            # Try to get file stats if it's a real file
            abs_path = file_pattern if os.path.isabs(file_pattern) else os.path.join(self.project_root, file_pattern)
            if os.path.exists(abs_path):
                try:
                    import datetime

                    mod_time = os.path.getmtime(abs_path)
                    mod_time_str = datetime.datetime.fromtimestamp(mod_time).strftime("%Y-%m-%d %H:%M")
                    file_data.append((rel_pattern, mod_time_str))
                except Exception:
                    file_data.append((rel_pattern, "unknown date"))
            else:
                file_data.append((rel_pattern, "pattern/missing"))

        file_data.sort()

        # Header with 80 col color formatting
        if directory_filter:
            theLable = cStr(f"Do Not Track Files in {directory_filter}", color.YELLOW)
        else:
            theLable = cStr("Do Not Track Files", color.YELLOW)
        printIt(f"{'-' * 80}")
        printIt(f"{'-' * 10} {theLable} {'-' * (80-3-len(theLable))}")
        printIt(f"{'-' * 80}")

        if not file_data and directory_filter:
            printIt(
                f"  No doNotTrack files found matching filter: {directory_filter}",
                label.WARN,
            )
            return

        for file_pattern, mod_time_str in file_data:
            # Remove redundant directory portion from display when filtering
            display_path = file_pattern
            if directory_filter and directory_filter not in [".", "", "root"]:
                # If the path starts with the filter, remove that portion
                if file_pattern.startswith(directory_filter + "/") or file_pattern.startswith(directory_filter + "\\"):
                    display_path = file_pattern[len(directory_filter) + 1 :]  # +1 to remove the slash
                # If it's an exact directory match, show just the filename
                elif os.path.dirname(file_pattern) == directory_filter:
                    display_path = os.path.basename(file_pattern)
            format_specifier = 80 - 10 - len(label.NOTRACKED)
            printIt(
                f"{cStr(display_path, color.YELLOW):{format_specifier}} {mod_time_str}",
                label.NOTRACKED,
            )

        filter_text = f" (filtered by {directory_filter})" if directory_filter else ""
        printIt(f"     Total doNotTrack entries{filter_text}: {len(file_data)}")

    def list_new_files(self, directory_filter: Optional[str] = None):
        """List all templates in the newTemplates directory, optionally filtered by directory path"""
        if not os.path.exists(self.new_templates_dir):
            printIt(
                f"New templates directory not found: {self.new_templates_dir}",
                label.ERROR,
            )
            return

        # Determine what we're listing
        if directory_filter:
            theLable = cStr(f"Templates in newTemplates/{directory_filter}", color.MAGENTA)
        else:
            theLable = cStr("Templates in newTemplates directory", color.MAGENTA)

        printIt(f"{'-' * 80}")
        printIt(f"{'-' * 10} {theLable} {'-' * (80-3-len(theLable))}")
        printIt(f"{'-' * 80}")

        template_count = 0
        for root, dirs, files in os.walk(self.new_templates_dir):
            for file in files:
                template_path = os.path.join(root, file)
                rel_path = os.path.relpath(template_path, self.new_templates_dir)

                # Apply directory filter if specified
                if directory_filter:
                    # Normalize paths for comparison
                    rel_dir = os.path.dirname(rel_path)

                    # Check if the file's directory matches the filter
                    filter_match = False

                    # Root level files when filter is ".", "", or "root"
                    if directory_filter in [".", "", "root"]:
                        if rel_dir == "":
                            filter_match = True
                    # Exact directory match
                    elif rel_dir == directory_filter:
                        filter_match = True
                    # Starts with filter (for subdirectories) - more precise check
                    elif directory_filter != "." and (
                        rel_dir.startswith(directory_filter + "/") or rel_dir.startswith(directory_filter + "\\")
                    ):
                        filter_match = True
                    # Check if just the directory basename matches (e.g., "templates" matches "src/commands/templates")
                    elif directory_filter != "." and os.path.basename(rel_dir) == directory_filter:
                        filter_match = True

                    if not filter_match:
                        continue

                # Show file size and modification time
                try:
                    stat_info = os.stat(template_path)
                    file_size = stat_info.st_size
                    mod_time = os.path.getmtime(template_path)
                    import datetime

                    mod_time_str = datetime.datetime.fromtimestamp(mod_time).strftime("%Y-%m-%d %H:%M")

                    # Remove redundant directory portion from display when filtering
                    display_path = rel_path
                    if directory_filter and directory_filter not in [".", "", "root"]:
                        # If the path starts with the filter, remove that portion
                        if rel_path.startswith(directory_filter + "/") or rel_path.startswith(directory_filter + "\\"):
                            display_path = rel_path[len(directory_filter) + 1 :]  # +1 to remove the slash
                        # If it's an exact directory match, show just the filename
                        elif os.path.dirname(rel_path) == directory_filter:
                            display_path = os.path.basename(rel_path)

                    format_specifier = 80 - 10 - len(label.NEWTMPL)
                    printIt(
                        f"{cStr(display_path, color.MAGENTA):{format_specifier}} {mod_time_str}",
                        label.NEWTMPL,
                    )
                    template_count += 1
                except Exception as e:
                    printIt(
                        f"  {cStr(rel_path, color.YELLOW):50} (error reading file info)",
                        label.WARN,
                    )
                    template_count += 1

        if template_count == 0:
            if directory_filter:
                printIt(
                    f"  No templates found matching filter: {directory_filter}",
                    label.WARN,
                )
            else:
                printIt("  No templates found", label.WARN)
        else:
            filter_text = f" (filtered by {directory_filter})" if directory_filter else ""
            printIt(f"     Total templates{filter_text}: {template_count}")

    def get_template_files(self, template_pattern: str = "") -> Tuple[list[str], str]:
        """
        List all template files in the project, optionally selected by template_pattern.

        template_pattern can be a directory, filename, or glob template_pattern (e.g., "src/pi/templates/*.py").
        If template_pattern is None, all template files from self.project_root/src/packName/templates.

        """
        template_files = []
        # Determine the pi templates directory relative to project root
        package_name = self.sync_data.get("fields", {}).get("name", "pi")
        templates_dir = os.path.join(self.project_root, "src", package_name, "templates")

        if not os.path.exists(templates_dir):
            printIt(
                f"{package_name} templates directory not found: {templates_dir}",
                label.ERROR,
            )
            return template_files, package_name

        pack_tmpl_dir = ""  # Default to empty if not found
        # Walk through the templates directory base on the provided pattern
        if template_pattern:
            # If pattern contains glob chars, expand and walk matches
            if any(ch in template_pattern for ch in ["*", "?", "["]):
                matches = glob(template_pattern, recursive=True)
                if not matches:
                    # try using templates_dir with packName dir as base
                    pack_tmpl_dir = self.package_name
                    glob_pattern = os.path.join(templates_dir, pack_tmpl_dir, template_pattern)
                    matches = glob(glob_pattern, recursive=True)

                if not matches:
                    # see if pattern base_dir is a package name
                    pack_tmpl_dir = os.path.dirname(template_pattern).split(os.sep)[0]
                    chk_dir = os.path.join(templates_dir, pack_tmpl_dir)
                    if os.path.isdir(chk_dir):
                        glob_pattern = os.path.join(templates_dir, template_pattern)
                        matches = glob(glob_pattern, recursive=True)

                if not matches:
                    printIt(f"No templates match pattern: {template_pattern}", label.ERROR)
                    return template_files, package_name

                if not pack_tmpl_dir and matches:
                    pack_tmpl_dir = matches[0].split(os.sep)[-2]  # Get the package name from the first match

                for m in matches:
                    if os.path.isdir(m):
                        for root, dirs, files in os.walk(m):
                            if "__pycache__" in root:
                                continue
                            for file in files:
                                file_path = os.path.join(root, file)
                                if os.path.isfile(file_path):
                                    template_files.append(file_path)
                    elif os.path.isfile(m):
                        if "__pycache__" in m:
                            continue
                        template_files.append(m)
            else:
                # Treat as a direct path
                absPath = os.path.abspath(template_pattern)
                printIt("absPath", absPath, label.DEBUG)
                pattern = r"(\w+)/src/\1"
                match = re.search(pattern, absPath)
                if match:
                    relative_path = os.path.relpath(absPath, self.project_root)
                    rel_spllit = relative_path.split(os.sep)
                    if len(rel_spllit) > 3:
                        pack_tmpl_dir = rel_spllit[3]  # Get the package name from the path

                if not pack_tmpl_dir:
                    return template_files, package_name

                if os.path.isdir(template_pattern):
                    for root, dirs, files in os.walk(template_pattern):
                        if "__pycache__" in root:
                            continue
                        for file in files:
                            file_path = os.path.join(root, file)
                            if os.path.isfile(file_path):
                                template_files.append(file_path)
                elif os.path.isfile(template_pattern):
                    template_files.append(template_pattern)
                else:
                    printIt(
                        f"Template pattern does not exist: {template_pattern}",
                        label.ERROR,
                    )
        else:
            # No pattern provided, list all templates in the directory
            for root, dirs, files in os.walk(templates_dir):
                if "__pycache__" in root:
                    continue
                for file in files:
                    file_path = os.path.join(root, file)
                    if os.path.isfile(file_path):
                        template_files.append(file_path)

        return template_files, pack_tmpl_dir

    def _backup_sync_file_and_rotate(self, keep: int = 5) -> Optional[str]:
        """Backup current genTempSyncData.json into genTempSyncData_bak/ and rotate old backups.

        Returns the backup path on success, or None on failure.
        """
        import shutil
        import time

        try:
            bak_dir = os.path.join(self.project_root, "genTempSyncData_bak")
            os.makedirs(bak_dir, exist_ok=True)

            timestamp = int(time.time())
            bak_name = f"genTempSyncData.json.bak_{timestamp}"
            bak_path = os.path.join(bak_dir, bak_name)

            # Copy the current sync data file into the backup directory
            shutil.copy2(self.sync_data_file, bak_path)
            printIt(f"Backed up corrupt genTempSyncData.json to {bak_path}", label.INFO)
        except Exception as e:
            printIt(f"Could not backup genTempSyncData.json: {e}", label.WARN)
            return None

        # Rotation: keep only the `keep` most recent backup files.
        try:
            files = [f for f in os.listdir(bak_dir) if f.startswith("genTempSyncData.json.bak_")]

            def extract_ts(fname: str) -> int:
                try:
                    return int(fname.rsplit(".bak_", 1)[1])
                except Exception:
                    return 0

            # Sort by timestamp descending (newest first)
            files_sorted = sorted(files, key=extract_ts, reverse=True)

            # Remove older backups beyond the keep count
            for old_fname in files_sorted[keep:]:
                old_path = os.path.join(bak_dir, old_fname)
                try:
                    os.remove(old_path)
                    printIt(f"Removed old backup: {old_path}", label.DEBUG)
                except Exception as e:
                    printIt(f"Failed to remove old backup {old_path}: {e}", label.WARN)
        except Exception as e:
            printIt(f"Error rotating backups in {bak_dir}: {e}", label.WARN)

        return bak_path
