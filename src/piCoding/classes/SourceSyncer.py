import os
import hashlib
import json
import shutil
import traceback
import subprocess
import datetime
from string import Template
from typing import Dict, Any, List, Optional, Tuple

from ..defs.logIt import printIt, label, cStr, color
from ..defs.utilities import calculate_md5, split_args, safe_input, load_template
from ..classes.optSwitches import getCmdSwitchOptions
from ..classes.CommandManager import command_manager
from ..classes.writeCLIPackage import WriteCLIPackage
from ..classes.TemplateSyncer import TemplateSyncer


class SourceSyncer:
    def __init__(self, argParse):
        self.templateSyncer = TemplateSyncer(argParse)
        self.arguments = self.templateSyncer.args.arguments
        # printIt(f"arguments:\n{self.arguments}", label.DEBUG)
        self.sync_data = self.templateSyncer.sync_data
        self.project_root = self.templateSyncer.project_root
        self.package_name = self.templateSyncer.package_name

    def pull_tracked_files(self, source_package_path: str):
        """Pull tracked files from another package's newTemplates directory"""
        if not os.path.exists(source_package_path):
            printIt(f"Source package path does not exist: {source_package_path}", label.ERROR)
            return

        source_new_templates = os.path.join(source_package_path, "newTemplates")
        if not os.path.exists(source_new_templates):
            printIt(f"Source package has no newTemplates directory: {source_new_templates}", label.ERROR)
            return

        # Try to determine source package name
        source_pkg_name = os.path.basename(source_package_path)
        try:
            source_gen = os.path.join(source_package_path, "genTempSyncData.json")
            if os.path.exists(source_gen):
                with open(source_gen, "r", encoding="utf-8") as lg:
                    lgdata = json.load(lg)
                    fields = lgdata.get("fields", {})
                    if fields and "name" in fields:
                        source_pkg_name = fields["name"]
        except Exception:
            pass

        # Determine local package name
        local_pkg_name = self.package_name
        try:
            local_gen = os.path.join(self.project_root, "genTempSyncData.json")
            if os.path.exists(local_gen):
                with open(local_gen, "r", encoding="utf-8") as lg:
                    lgdata = json.load(lg)
                    fields = lgdata.get("fields", {})
                    if fields and "name" in fields:
                        local_pkg_name = fields["name"]
        except Exception:
            pass

        # Ensure local newTemplates exists
        os.makedirs(self.templateSyncer.new_templates_dir, exist_ok=True)

        printIt(f"Pulling templates from {source_new_templates}...", label.INFO)
        printIt(f"Mapping package: {source_pkg_name} -> {local_pkg_name}", label.INFO)

        count = 0
        for root, dirs, files in os.walk(source_new_templates):
            for file in files:
                src_file = os.path.join(root, file)
                rel_path = os.path.relpath(src_file, source_new_templates)

                # Check if we need to re-map the path
                # If path starts with source_pkg_name, replace with local_pkg_name
                parts = rel_path.split(os.sep)
                if parts[0] == source_pkg_name:
                    parts[0] = local_pkg_name
                    new_rel_path = os.path.join(*parts)
                else:
                    new_rel_path = rel_path

                dst_file = os.path.join(self.templateSyncer.new_templates_dir, new_rel_path)

                os.makedirs(os.path.dirname(dst_file), exist_ok=True)
                shutil.copy2(src_file, dst_file)
                printIt(f"  Pulled: {new_rel_path}", label.COPYED)
                count += 1

        printIt(f"Pulled {count} templates.", label.INFO)

    def push_tracked_files(
        self, force: bool = False, template_patterns: Optional[List[str]] = None, target_dir: Optional[str] = None
    ):
        """Pull tracked files from specified template paths and generate a
        the source file it represents, using subtitution data for the calling package.
        """
        # Check if sync data is available for the target package
        if not self.sync_data:
            printIt("No sync data available", label.ERROR)
            return

        # Create a WriteCLIPackage instance to render templates consistently
        # Prefer local genTempSyncData.json fields.name (or cwd basename) for packName
        local_fields = {}
        try:
            local_gen = os.path.join(self.project_root, "genTempSyncData.json")
            if os.path.exists(local_gen):
                with open(local_gen, "r", encoding="utf-8") as lg:
                    lgdata = json.load(lg)
                    local_fields = lgdata.get("fields", {}) or {}
        except Exception:
            local_fields = {}

        # If target_dir is specified, we might want to use the target's name?
        if target_dir and os.path.exists(os.path.join(target_dir, "genTempSyncData.json")):
            try:
                with open(os.path.join(target_dir, "genTempSyncData.json"), "r", encoding="utf-8") as lg:
                    target_data = json.load(lg)
                    target_fields = target_data.get("fields", {})
                    if target_fields:
                        local_fields = target_fields
                        printIt(f"Using fields from target directory: {local_fields.get('name')}", label.INFO)
            except Exception:
                pass

        if "name" not in local_fields or not local_fields.get("name"):
            # fallback to directory name
            local_fields.setdefault("name", os.path.basename(self.project_root))

        # When using the writer purely for rendering templates from an external
        # inventory, disable local template discovery to avoid spurious warnings
        # about missing templates under `src/piCoding/templates/...`.
        writer = WriteCLIPackage(local_fields, False, False)

        # determin if self.arguments[1] exists and if is a template pattern, directory, or file
        templates_dir = os.path.join(
            self.project_root, "src", self.package_name, "templates"
        )  # Use self.package_name which is basename

        # If template_patterns is passed, use it.
        if template_patterns:
            pass
        else:
            template_patterns = [os.path.join(templates_dir, self.package_name)]

        # get the template file(s)
        all_template_files = []
        pack_tmpl_dir = ""

        if template_patterns:
            for pat in template_patterns:
                # If pat is relative, make it absolute relative to templates_dir?
                # Or just pass it if it looks like a glob.
                if not os.path.isabs(pat):
                    pat = os.path.join(templates_dir, pat)

                # Handle directory case
                if os.path.isdir(pat):
                    pat = os.path.join(pat, "**", "*")

                t_files, p_dir = self.templateSyncer.get_template_files(pat)
                all_template_files.extend(t_files)
                if not pack_tmpl_dir:
                    pack_tmpl_dir = p_dir

        template_files = sorted(list(set(all_template_files)))

        printIt(f"Found {len(template_files)} template(s) to process", label.INFO)

        # printIt("\n".join(template_files), label.DEBUG)

        src_file_name = ""
        for temp_file_name in template_files:
            # printIt(f"tmp_file_name: {temp_file_name}", label.DEBUG)
            srcStr = os.path.join("src", self.templateSyncer.package_name, "templates", pack_tmpl_dir)

            # When target_dir is specified, use the target package name in the replacement
            target_pkg_name = local_fields.get("name", self.templateSyncer.package_name)
            rplStr = os.path.join("src", target_pkg_name)

            src_file_name = temp_file_name.replace(srcStr, rplStr).replace("_template", "")

            # If target_dir is specified, rebase the path from project_root to target_dir
            if target_dir:
                # Get relative path from project_root
                try:
                    rel_path = os.path.relpath(src_file_name, self.project_root)
                    # Rebuild path using target_dir as base
                    src_file_name = os.path.join(target_dir, rel_path)
                except ValueError:
                    # If relpath fails, just use the original
                    pass
            # printIt(f"src_file_name: {src_file_name}", label.DEBUG)

            # If the source file doesn't exist, try common extensions
            if not os.path.exists(src_file_name):
                # try different extensions like md, json, yaml
                for ext in ["md", "json"]:
                    alt_src_file_name = src_file_name.rsplit(".", 1)[0] + "." + ext
                    if os.path.exists(alt_src_file_name):
                        src_file_name = alt_src_file_name

            # It the source file still doesn't exist try sefl.project_root directly
            if not os.path.exists(src_file_name):
                alt_src_file_name = os.path.join(self.project_root, os.path.basename(src_file_name))
                printIt(
                    f"Trying alternative source file path: {alt_src_file_name}",
                    label.DEBUG,
                )
                if not os.path.exists(alt_src_file_name):
                    for ext in ["md", "json"]:
                        alt_src_file_name = alt_src_file_name.rsplit(".", 1)[0] + "." + ext
                        if os.path.exists(alt_src_file_name):
                            src_file_name = alt_src_file_name
                else:
                    src_file_name = alt_src_file_name

            # It the source file still doesn't exist try sefl.project_root/.github directly
            if not os.path.exists(src_file_name):
                alt_src_file_name = os.path.join(self.project_root, ".github", os.path.basename(src_file_name))
                if not os.path.exists(alt_src_file_name):
                    for ext in ["md", "json"]:
                        alt_src_file_name = alt_src_file_name.rsplit(".", 1)[0] + "." + ext
                        if os.path.exists(alt_src_file_name):
                            src_file_name = alt_src_file_name
                else:
                    src_file_name = alt_src_file_name

            # Read template content
            try:
                # get template name from basename without extension
                template_name = os.path.basename(temp_file_name).split(".")[0]
                # printIt(f"  Processing template: {template_name}", label.INFO)
                tmpl_obj = load_template(temp_file_name, template_name)
                # Use local_fields (which may be from target_dir) instead of self.sync_data["fields"]
                substitution_dict = local_fields
                if "packName" not in substitution_dict and "name" in substitution_dict:
                    substitution_dict["packName"] = substitution_dict["name"]
                file_content = tmpl_obj.substitute(substitution_dict)
            except Exception as e:
                # ingnore json, md, and yaml temp_file_name files
                print("temp_file_name:", temp_file_name)
                if temp_file_name.endswith((".json", ".md", ".yaml", ".yml")):
                    # read the template file content directly
                    try:
                        with open(temp_file_name, "r", encoding="utf-8") as f:
                            file_content = f.read()
                    except Exception as e:
                        printIt(
                            f"  Failed to read template {temp_file_name}: {e}",
                            label.ERROR,
                        )
                        continue
                else:
                    printIt(
                        f"  Failed to process template {temp_file_name}: {e}",
                        label.ERROR,
                    )
                    tb_str = "".join(traceback.format_exception(None, e, e.__traceback__))
                    printIt(f"push: \n{tb_str}", label.ERROR)
                    continue

            # Calculate md5 of the generated content
            empty_md5 = hashlib.md5("".encode("utf-8")).hexdigest()
            gen_md5 = hashlib.md5(file_content.encode("utf-8")).hexdigest() if file_content else empty_md5
            # printIt(f"  Generated content md5: {gen_md5}", label.DEBUG)

            target_exists = os.path.exists(src_file_name)
            target_md5 = empty_md5
            if target_exists:
                try:
                    # prefer project utility if available
                    try:
                        target_md5 = calculate_md5(src_file_name)
                    except Exception:
                        with open(
                            src_file_name,
                            "r",
                            encoding="utf-8",
                            errors="surrogateescape",
                        ) as tf:
                            target_md5 = hashlib.md5(tf.read().encode("utf-8")).hexdigest()
                except Exception as e:
                    printIt(f"  Could not read target {src_file_name}: {e}", label.WARN)

            # Compare and decide action
            if not target_exists:
                action = "create"
            elif gen_md5 is None or target_md5 is None:
                action = "replace"
            elif gen_md5 != target_md5:
                action = "replace"
            else:
                action = "identical"

            # Check whether to actually apply changes (default: dry-run)
            apply_now = force
            if not apply_now:
                if action == "replace":
                    printIt(f"{src_file_name}?", label.EXISTS)
                    user_input = safe_input(
                        f"Replace, review differance, or transfer to template? (y/n/diff/trans) [n]: "
                    )
                    if user_input.lower() == "diff":
                        # printIt(f"  Diffing {src_file_name} against generated content:", label.INFO)
                        try:
                            # Write generated content to a temp file for diffing
                            with open(".temp_generated_file", "w", encoding="utf-8") as temp_gen_f:
                                temp_gen_f.write(file_content)
                            # Use system diff tool
                            subprocess.run(["diff", "-u", src_file_name, ".temp_generated_file"])
                        except Exception as e:
                            printIt(f"  Failed to diff files: {e}", label.ERROR)
                        finally:
                            if os.path.exists(".temp_generated_file"):
                                os.remove(".temp_generated_file")
                        user_input = safe_input(f"  Replace {src_file_name}? (y/n/trans) [n]: ")

                    if user_input.lower() == "trans":
                        # transform the source to tramplate and write it to the template directory.
                        try:
                            # Read the existing source file content
                            with open(
                                src_file_name,
                                "r",
                                encoding="utf-8",
                                errors="surrogateescape",
                            ) as src_f:
                                src_content = src_f.read()
                            # Substitute placeholders in the template content
                            transformed_content = self.templateSyncer.convert_source_to_template(src_content)
                            # Write the transformed content back to the template file
                            with open(temp_file_name, "w", encoding="utf-8") as tmpl_f:
                                tmpl_f.write(transformed_content)
                            printIt(
                                f"  Transformed {src_file_name} and updated template {temp_file_name}",
                                label.REPLACED,
                            )
                        except Exception as e:
                            printIt(
                                f"  Failed to transform and update template: {e}",
                                label.ERROR,
                            )
                        user_input = "n"  # Do not apply changes after transformation

                    apply_now = user_input.lower() == "y"

                elif action == "create":
                    user_input = safe_input(f"  {src_file_name} does not exist. Create? (y/n) [n]: ")
                    apply_now = user_input.lower() == "y"

            # If identical, nothing to do
            if action == "identical":
                printIt(f"{src_file_name}", label.SAME)
                continue

            # Prepare backup and write if requested
            if not apply_now:
                printIt(
                    f"  Would {action}: {os.path.relpath(src_file_name, self.project_root)} (md5: {gen_md5})",
                    label.INFO,
                )
                continue

            # Apply: ensure destination directory exists
            dst_dir = os.path.dirname(src_file_name)
            if dst_dir and not os.path.exists(dst_dir):
                try:
                    os.makedirs(dst_dir, exist_ok=True)
                except Exception as e:
                    printIt(f"  Failed to create directory {dst_dir}: {e}", label.ERROR)
                    continue

            # If replacing, backup the old file
            if target_exists:
                try:
                    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    backup_root = os.path.join(self.project_root, ".template_backups", timestamp)
                    backup_path = os.path.join(backup_root, src_file_name)
                    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                    shutil.copy2(src_file_name, backup_path)
                    printIt(f"  Backed up {src_file_name} -> {backup_path}", label.INFO)
                except Exception as e:
                    printIt(f"  Failed to backup {src_file_name}: {e}", label.WARN)

            # Write generated content to target
            try:
                print("about to write", src_file_name)
                with open(src_file_name, "w", encoding="utf-8", errors="surrogateescape") as out_f:
                    out_f.write(file_content)
                printIt(f"  {action.capitalize()}d {src_file_name}", label.SAVED)
            except Exception as e:
                printIt(f"  Failed to write {src_file_name}: {e}", label.ERROR)
