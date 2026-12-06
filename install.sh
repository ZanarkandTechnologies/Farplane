#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$HOME/.codex"
TARGET_DIR_SET=0
RUNTIME="codex"
SKILLS_ONLY=0
SKILL_INSTALL_ARGS=()
usage() {
  cat <<'EOF'
Usage:
  bash install.sh [TARGET_DIR]
  bash install.sh --skills-only --list-skills [--target TARGET_DIR]
  bash install.sh --skills-only --search QUERY [--target TARGET_DIR]
  bash install.sh --skills-only --skills skill-a,skill-b [--target TARGET_DIR]
  bash install.sh --runtime claude [--target TARGET_DIR]
  bash install.sh --runtime antigravity [--target TARGET_DIR]

Full install installs the Farplane harness, renders skills, and renders config.toml.
Skills-only mode renders selected skills without rendering config.toml.

Claude runtime installs skills, a local "farplane" plugin (hooks + subagents),
and a CLAUDE.md import of the global contract. It never renders config.toml.

Antigravity runtime installs the global contract (AGENTS.md) and a curated core
set of skills into ~/.gemini/config (respecting the 24 KB per-file rule cap).

Options:
  --runtime NAME        codex (default), claude, or antigravity.
  --target DIR          Runtime home target. Defaults to ~/.codex, ~/.claude, or ~/.gemini/config.
  --skills-only         Use selected skill installer mode.
  --list-skills         List available skills.
  --search QUERY        Search skill names and descriptions.
  --search-skills QUERY Alias for --search.
  --skills NAMES        Comma-separated skill names to install.
  --skill NAME          Skill name to install; can be repeated.
  --prune-skills        Remove unselected symlinks managed by this repo.
  --dry-run             Preview selected skill install changes.
  --json                Print selected skill output as JSON.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --help|-h)
      usage
      exit 0
      ;;
    --target)
      if [ "$#" -lt 2 ]; then
        echo "--target requires a directory" >&2
        exit 2
      fi
      TARGET_DIR="$2"
      TARGET_DIR_SET=1
      shift 2
      ;;
    --runtime)
      if [ "$#" -lt 2 ] || { [ "$2" != "codex" ] && [ "$2" != "claude" ] && [ "$2" != "antigravity" ]; }; then
        echo "--runtime requires codex, claude, or antigravity" >&2
        exit 2
      fi
      RUNTIME="$2"
      shift 2
      ;;
    --skills-only)
      SKILLS_ONLY=1
      shift
      ;;
    --list-skills)
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("--list")
      shift
      ;;
    --search|--search-skills)
      if [ "$#" -lt 2 ]; then
        echo "$1 requires a query" >&2
        exit 2
      fi
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("--search" "$2")
      shift 2
      ;;
    --skills)
      if [ "$#" -lt 2 ]; then
        echo "--skills requires a comma-separated list" >&2
        exit 2
      fi
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("--skills" "$2")
      shift 2
      ;;
    --skill)
      if [ "$#" -lt 2 ]; then
        echo "--skill requires a skill name" >&2
        exit 2
      fi
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("--skill" "$2")
      shift 2
      ;;
    --prune-skills)
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("--prune")
      shift
      ;;
    --dry-run|--json)
      SKILLS_ONLY=1
      SKILL_INSTALL_ARGS+=("$1")
      shift
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [ "$TARGET_DIR_SET" -eq 1 ]; then
        echo "Only one target directory can be provided" >&2
        exit 2
      fi
      TARGET_DIR="$1"
      TARGET_DIR_SET=1
      shift
      ;;
  esac
done

if [ "$RUNTIME" = "claude" ] && [ "$TARGET_DIR_SET" -eq 0 ]; then
  TARGET_DIR="$HOME/.claude"
elif [ "$RUNTIME" = "antigravity" ] && [ "$TARGET_DIR_SET" -eq 0 ]; then
  TARGET_DIR="$HOME/.gemini/config"
fi

# Global Codex links must never point into an ephemeral linked worktree. A task
# may test there, but only the primary checkout owns ~/.codex installation.
if command -v git >/dev/null 2>&1; then
  CURRENT_GIT_DIR="$(git -C "$REPO_DIR" rev-parse --path-format=absolute --git-dir 2>/dev/null || true)"
  COMMON_GIT_DIR="$(git -C "$REPO_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$CURRENT_GIT_DIR" ] && [ -n "$COMMON_GIT_DIR" ] && [ "$CURRENT_GIT_DIR" != "$COMMON_GIT_DIR" ]; then
    echo "Install blocked: global Codex installation must come from the primary Farplane checkout, not linked worktree $REPO_DIR" >&2
    exit 2
  fi
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_ROOT="${TARGET_DIR}/.install-backups/${STAMP}"
LOCAL_TOML_FILE="${TARGET_DIR}/config.local.toml"
LOCAL_TOML_MARKER="# Machine-local config appended from config.local.toml"
INSTALL_BIN_FILES=(
  farplane
  farplane.py
)
INSTALL_HOOK_DIRS=(
  continuation
  response-length
  stop-gate
  lifecycle-telemetry
  skill-length
  skill-invocation
  foreground-wait
  after-reset
  worktree-guard
  spend-approval
  turn-clock
  evidence-mode
  user-turn
  wireframe-first
  shared
)
RETIRED_INSTALL_PATHS=(
  bin/ticket_runtime.py
  bin/ticket-runtime
  bin/farplane_boards.py
  bin/farplane_compute.py
  bin/farplane_invocation.py
  bin/runtime_telemetry.py
  bin/user_turn.py
  bin/_compat.py
  bin/runtime
  bin/file_growth_hook.py
  hooks/farplane_file_change.py
  hooks/farplane_local_event.py
  docs/review
)

if [ "$SKILLS_ONLY" -eq 1 ]; then
  if [ "${#SKILL_INSTALL_ARGS[@]}" -eq 0 ]; then
    SKILL_INSTALL_ARGS+=("--list")
  fi
  python3 "$REPO_DIR/skills/harness/scripts/install_selected_skills.py" \
    --repo "$REPO_DIR" \
    --target "$TARGET_DIR" \
    "${SKILL_INSTALL_ARGS[@]}"
  exit 0
fi

install_claude_runtime() {
  local hook_name
  echo "Installing Claude Code harness from $REPO_DIR to $TARGET_DIR"
  mkdir -p "$TARGET_DIR/$1/hooks" "$TARGET_DIR/skills" "$TARGET_DIR/agents"
  copy_path "$REPO_DIR/runtimes/AGENTS.md" "$TARGET_DIR/$1/AGENTS.md"
  for hook_name in "${INSTALL_HOOK_DIRS[@]}"; do
    link_path "$REPO_DIR/hooks/$hook_name" "$TARGET_DIR/$1/hooks/$hook_name"
  done
  python3 "$REPO_DIR/skills/harness/scripts/install_selected_skills.py" \
    --repo "$REPO_DIR" \
    --target "$TARGET_DIR" \
    --all \
    --prune
  python3 "$REPO_DIR/bin/core/farplane_claude_install.py" --repo "$REPO_DIR" --target "$TARGET_DIR"
  # Desk profiles are regenerated whole: every file in desks/ comes from the render.
  render_skill_profiles >/dev/null
  rm -rf -- "$TARGET_DIR/$1/desks"
  mkdir -p "$TARGET_DIR/$1/desks"
  cp "$PROFILE_RENDER_DIR"/claude/*.settings.json "$TARGET_DIR/$1/desks/"
  echo "Done. Restart Claude Code sessions to load new hooks, skills, and farplane:* subagents."
  echo "Hook secrets still resolve from the Codex install (~/.codex/config.toml) or runtime env."
}

install_antigravity_runtime() {
  local core_skills="visual-design,diagramming,unblock,ml-autoresearch,outbound-check,harness,goal-advisor,code-health,eval,review,commit"
  local agents_bytes
  echo "Installing Antigravity harness from $REPO_DIR to $TARGET_DIR"
  mkdir -p "$TARGET_DIR" "$TARGET_DIR/skills"
  agents_bytes="$(wc -c < "$REPO_DIR/runtimes/AGENTS.md" | tr -d ' ')"
  if [ "$agents_bytes" -gt 24000 ]; then
    echo "Warning: runtimes/AGENTS.md is ${agents_bytes} bytes (Antigravity truncates rule files over 24000 bytes)." >&2
  fi
  copy_path "$REPO_DIR/runtimes/AGENTS.md" "$TARGET_DIR/AGENTS.md"
  python3 "$REPO_DIR/skills/harness/scripts/install_selected_skills.py" \
    --repo "$REPO_DIR" \
    --target "$TARGET_DIR" \
    --skills "$core_skills" \
    --prune
  echo "Done. New Antigravity conversations will load $TARGET_DIR/AGENTS.md and core skills."
}

render_config() {
  local config_template="${1:-$REPO_DIR/runtimes/codex/config.toml.example}"
  local skill_profile_matrix="${2:-}"
  if [ -e "$TARGET_DIR/config.toml" ]; then
    python3 - "$TARGET_DIR/config.toml" "$LOCAL_TOML_FILE" "$LOCAL_TOML_MARKER" <<'PY'
from pathlib import Path
import re
import sys

config_path = Path(sys.argv[1])
local_path = Path(sys.argv[2])
marker = sys.argv[3]

text = config_path.read_text()
local_text = local_path.read_text() if local_path.exists() else ""

if marker in text:
    candidate_text = text.split(marker, 1)[1]
else:
    candidate_text = text

# `[[array]]` headers open their own block too, so lines after one never ride on the table before it.
header_re = re.compile(r"^\[\[?([^\]]+)\]\]?\s*$")
preserve_exact = {"desktop", "hooks.state"}
preserve_prefixes = ("plugins.", "projects.", "hooks.state.", "marketplaces.")


def table_blocks(source: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    current_header: str | None = None
    current_lines: list[str] = []
    for line in source.splitlines():
        match = header_re.match(line)
        if match:
            if current_header is not None:
                blocks.append((current_header, "\n".join(current_lines).rstrip() + "\n"))
            current_header = match.group(1)
            current_lines = [line]
        elif current_header is not None:
            current_lines.append(line)
    if current_header is not None:
        blocks.append((current_header, "\n".join(current_lines).rstrip() + "\n"))
    return blocks


def should_preserve(header: str) -> bool:
    return header in preserve_exact or header.startswith(preserve_prefixes)


local_blocks = dict(table_blocks(local_text))
missing_blocks = []
updated_count = 0
for header, block in table_blocks(candidate_text):
    if not should_preserve(header):
        continue
    if header not in local_blocks:
        missing_blocks.append(block)
    elif local_blocks[header].strip() != block.strip():
        # Codex rewrites a table in place when the operator re-approves it (a changed hook gets a
        # new trusted_hash); keep that newer copy so a re-render never reverts the approval.
        local_text = local_text.replace(local_blocks[header].rstrip(), block.rstrip(), 1)
        updated_count += 1

if updated_count and not missing_blocks:
    local_path.write_text(local_text)
    print(f"Updated {updated_count} machine-local TOML table(s) in {local_path}")

if missing_blocks:
    prefix = local_text.rstrip()
    if prefix:
        prefix += "\n\n"
    else:
        prefix = "# Machine-local TOML appended after the managed template.\n\n"
    local_path.write_text(prefix + "\n".join(missing_blocks).rstrip() + "\n")
    print(f"Preserved {len(missing_blocks)} machine-local TOML table(s) in {local_path}")
PY
  fi

  if [ -e "$TARGET_DIR/config.toml" ]; then
    mkdir -p "$BACKUP_ROOT"
    cp "$TARGET_DIR/config.toml" "$BACKUP_ROOT/config.toml"
  fi

  python3 - "$config_template" "$TARGET_DIR/config.toml" "$LOCAL_TOML_FILE" "$TARGET_DIR" "$REPO_DIR" "$skill_profile_matrix" <<'PY'
from pathlib import Path
import json
import os
import re
import sys
import tomllib

template_path = Path(sys.argv[1])
output_path = Path(sys.argv[2])
local_toml_path = Path(sys.argv[3])
target_dir = sys.argv[4]
repo_dir = Path(sys.argv[5])
skill_profile_matrix_path = Path(sys.argv[6]) if sys.argv[6] else None
core_dir = repo_dir / "bin" / "core"
if str(core_dir) not in sys.path:
    sys.path.insert(0, str(core_dir))

from runtime_config import load_runtime_env

env = load_runtime_env({"CODEX_HOME": target_dir, **os.environ})

required = ["CODEX_HOME", "REF_API_KEY", "NOTION_TOKEN"]
missing = [key for key in required if not env.get(key) or env[key].startswith("YOUR_") or env[key].startswith("__")]
if missing:
    raise SystemExit(
        "Missing required runtime values. Run through a secret injector such as "
        "`doppler run -- farplane install`, export env vars for this run, or "
        "use private ~/.farplane/config.toml as a fallback/cache: "
        + ", ".join(missing)
    )

text = template_path.read_text()
managed_config_marker = "# Managed template for ~/.codex/config.toml."

# `farplane notify disable` removes the top-level notify setting. Preserve that
# explicit choice when the installer re-renders a config it previously managed;
# otherwise every install would silently re-enable notifications from the
# template. Fresh or externally managed Codex configs still receive the
# template default.
if output_path.exists():
    previous_text = output_path.read_text(encoding="utf-8")
    if previous_text.startswith(managed_config_marker):
        try:
            previous_config = tomllib.loads(previous_text)
        except tomllib.TOMLDecodeError as exc:
            raise SystemExit(f"Unable to preserve notify preference from {output_path}: {exc}") from exc

        previous_notify = previous_config.get("notify")
        if previous_notify is not None and (
            not isinstance(previous_notify, list)
            or not all(isinstance(item, str) for item in previous_notify)
        ):
            raise SystemExit(f"Unable to preserve notify preference from {output_path}: notify must be a string array")

        for index, line in enumerate(text.splitlines(keepends=True)):
            if re.match(r"^notify\s*=", line):
                rendered_lines = text.splitlines(keepends=True)
                if previous_notify is None:
                    del rendered_lines[index]
                else:
                    rendered_lines[index] = f"notify = {json.dumps(previous_notify)}\n"
                text = "".join(rendered_lines)
                break

replacements = {
    "__CODEX_HOME__": env["CODEX_HOME"],
    "__REF_API_KEY__": env["REF_API_KEY"],
    "__NOTION_TOKEN__": env["NOTION_TOKEN"],
    "__FARPLANE_CONVEX_SITE_URL__": env.get("FARPLANE_CONVEX_SITE_URL", ""),
    "__FARPLANE_TELEMETRY_TOKEN__": env.get("FARPLANE_TELEMETRY_TOKEN", ""),
    "__FARPLANE_CONSOLE_KEY__": env.get("FARPLANE_CONSOLE_KEY", ""),
    "__LIVEKIT_URL__": env.get("LIVEKIT_URL", ""),
    "__LIVEKIT_API_KEY__": env.get("LIVEKIT_API_KEY", ""),
    "__LIVEKIT_API_SECRET__": env.get("LIVEKIT_API_SECRET", ""),
    "__LIVEKIT_PHONE_NUMBER__": env.get("LIVEKIT_PHONE_NUMBER", ""),
    "__LIVEKIT_PHONE_NUMBER_ID__": env.get("LIVEKIT_PHONE_NUMBER_ID", ""),
    "__LIVEKIT_SIP_DISPATCH_RULE_ID__": env.get("LIVEKIT_SIP_DISPATCH_RULE_ID", ""),
    "__LIVEKIT_SIP_TRUNK_ID__": env.get("LIVEKIT_SIP_TRUNK_ID", ""),
    "__LIVEKIT_SIP_NUMBER__": env.get("LIVEKIT_SIP_NUMBER", ""),
    "__LIVEKIT_SIP_OUTBOUND_ADDRESS__": env.get("LIVEKIT_SIP_OUTBOUND_ADDRESS", ""),
    "__LIVEKIT_SIP_AUTH_USERNAME__": env.get("LIVEKIT_SIP_AUTH_USERNAME", ""),
    "__LIVEKIT_SIP_AUTH_PASSWORD__": env.get("LIVEKIT_SIP_AUTH_PASSWORD", ""),
    "__TELNYX_API_KEY__": env.get("TELNYX_API_KEY", ""),
    "__FISH_API_KEY__": env.get("FISH_API_KEY", ""),
    "__FISH_AUDIO_REFERENCE_ID__": env.get("FISH_AUDIO_REFERENCE_ID", ""),
    "__FISH_AUDIO_MODEL__": env.get("FISH_AUDIO_MODEL", ""),
    "__FISH_AUDIO_LATENCY_MODE__": env.get("FISH_AUDIO_LATENCY_MODE", ""),
    "__FARPLANE_REMINDER_PHONE__": env.get("FARPLANE_REMINDER_PHONE", ""),
    "__FARPLANE_PHONE_REMINDER_AGENT_NAME__": env.get("FARPLANE_PHONE_REMINDER_AGENT_NAME", ""),
}
for needle, value in replacements.items():
    text = text.replace(needle, value)

if skill_profile_matrix_path is not None:
    try:
        skill_profile_matrix = skill_profile_matrix_path.read_text().strip()
    except OSError as exc:
        raise SystemExit(f"Unable to read generated skill profile matrix: {exc}") from exc
    if skill_profile_matrix:
        text = text.rstrip() + "\n\n" + skill_profile_matrix + "\n"

marker = "# Machine-local config appended from config.local.toml"

if local_toml_path.exists():
    local_text = local_toml_path.read_text().strip()
    if local_text:
        text = text.rstrip() + "\n\n" + marker + "\n\n" + local_text + "\n"
else:
    text = text.rstrip() + "\n"

output_path.write_text(text)
PY

  echo "Rendered $TARGET_DIR/config.toml from runtimes/codex/config.toml.example"
  if [ -e "$LOCAL_TOML_FILE" ]; then
    echo "Appended machine-local TOML from $LOCAL_TOML_FILE"
  fi
}

link_path() {
  local src="$1"
  local dest="$2"
  local relative
  local backup_dest

  mkdir -p "$(dirname "$dest")"

  if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ]; then
    return 0
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    relative="${dest#${TARGET_DIR}/}"
    backup_dest="${BACKUP_ROOT}/${relative}"
    mkdir -p "$(dirname "$backup_dest")"
    mv "$dest" "$backup_dest"
  fi

  ln -s "$src" "$dest"
}

copy_path() {
  local src="$1"
  local dest="$2"
  local relative
  local backup_dest

  mkdir -p "$(dirname "$dest")"

  if [ -f "$dest" ] && [ ! -L "$dest" ] && cmp -s "$src" "$dest"; then
    return 0
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    relative="${dest#${TARGET_DIR}/}"
    backup_dest="${BACKUP_ROOT}/${relative}"
    mkdir -p "$(dirname "$backup_dest")"
    mv "$dest" "$backup_dest"
  fi

  cp "$src" "$dest"
}

link_global_cli() {
  local src="$1"
  local link_dir="${FARPLANE_CLI_LINK_DIR:-$HOME/.local/bin}"
  local dest="$link_dir/farplane"
  local backup_dest

  if [ "${FARPLANE_SKIP_GLOBAL_CLI:-0}" = "1" ]; then
    echo "Skipped global farplane CLI link because FARPLANE_SKIP_GLOBAL_CLI=1"
    return 0
  fi

  mkdir -p "$link_dir"

  if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ]; then
    echo "Global farplane CLI already linked at $dest"
    return 0
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    backup_dest="$BACKUP_ROOT/global-bin/farplane"
    mkdir -p "$(dirname "$backup_dest")"
    mv "$dest" "$backup_dest"
    echo "Backed up existing global farplane CLI to $backup_dest"
  fi

  ln -s "$src" "$dest"
  echo "Linked global farplane CLI at $dest"
  case ":$PATH:" in
    *":$link_dir:"*) ;;
    *) echo "Note: add $link_dir to PATH to run farplane from any shell." ;;
  esac
}

PROFILE_RENDER_DIR=""

cleanup_profile_render() {
  if [ -n "$PROFILE_RENDER_DIR" ] && [ -d "$PROFILE_RENDER_DIR" ]; then
    rm -rf -- "$PROFILE_RENDER_DIR"
  fi
}

render_skill_profiles() {
  PROFILE_RENDER_DIR="$(mktemp -d "${TMPDIR:-/tmp}/farplane-skill-profiles.XXXXXX")"
  python3 "$REPO_DIR/skills/harness/scripts/render_skill_profiles.py" \
    --repo "$REPO_DIR" \
    --output-dir "$PROFILE_RENDER_DIR"
}

install_rendered_skill_profiles() {
  local installed_profile
  local rendered_profile
  local relative
  local backup_dest

  for installed_profile in "$TARGET_DIR"/*.config.toml; do
    if { [ -e "$installed_profile" ] || [ -L "$installed_profile" ]; } && \
      grep -qF '# BEGIN FARPLANE GENERATED SKILL PROFILE' "$installed_profile"; then
      relative="${installed_profile#${TARGET_DIR}/}"
      backup_dest="$BACKUP_ROOT/$relative"
      mkdir -p "$(dirname "$backup_dest")"
      mv "$installed_profile" "$backup_dest"
    fi
  done

  for rendered_profile in "$PROFILE_RENDER_DIR"/profiles/*.config.toml; do
    copy_path "$rendered_profile" "$TARGET_DIR/$(basename "$rendered_profile")"
  done
}

# Memory repo: thread notes and Wiki pages, local-only (docs/guides/wiki-and-entities.md).
ensure_memory_repo() {
  local memory_dir="${FARPLANE_MEMORY_DIR:-$HOME/.farplane/memory}"
  if [ ! -d "$memory_dir/.git" ]; then
    mkdir -p "$memory_dir/projects" "$memory_dir/entities"
    printf '.obsidian/workspace*.json\n.DS_Store\nentities/*.json\n' > "$memory_dir/.gitignore"
    git -C "$memory_dir" init -q -b main
    echo "Created local memory repo at $memory_dir"
  fi
  printf '#!/bin/sh\necho "memory repo is local-only: push blocked" >&2\nexit 1\n' > "$memory_dir/.git/hooks/pre-push"
  chmod +x "$memory_dir/.git/hooks/pre-push"
}

trap cleanup_profile_render EXIT
ensure_memory_repo

if [ "$RUNTIME" = "claude" ]; then
  install_claude_runtime farplane
  exit 0
fi

if [ "$RUNTIME" = "antigravity" ]; then
  install_antigravity_runtime
  exit 0
fi

echo "Installing Codex harness from $REPO_DIR to $TARGET_DIR"

mkdir -p "$TARGET_DIR" "$TARGET_DIR/agents" "$TARGET_DIR/skills" "$TARGET_DIR/rules" "$TARGET_DIR/bin" "$TARGET_DIR/hooks"
render_skill_profiles

for relative in "${RETIRED_INSTALL_PATHS[@]}"; do
  retired_path="$TARGET_DIR/$relative"
  if [ -e "$retired_path" ] || [ -L "$retired_path" ]; then
    backup_dest="$BACKUP_ROOT/$relative"
    mkdir -p "$(dirname "$backup_dest")"
    mv "$retired_path" "$backup_dest"
    echo "Retired $retired_path (backup: $backup_dest)"
  fi
done

if [ "$REPO_DIR" = "$(cd "$TARGET_DIR" && pwd)" ]; then
  echo "Repo is already the live Codex home. Skipping symlink install."
  install_rendered_skill_profiles
  render_config "" "$PROFILE_RENDER_DIR/base.config.toml"
  link_global_cli "$TARGET_DIR/bin/farplane"

  echo "Done."
  echo "Next: prefer runtime env for secrets (for example: doppler run -- farplane install); use ~/.farplane/config.toml only as a private fallback/cache."
  echo "Run: farplane doctor"
  exit 0
fi

copy_path "$REPO_DIR/runtimes/AGENTS.md" "$TARGET_DIR/AGENTS.md"
if [ -f "$REPO_DIR/hooks/hooks.json" ]; then
  link_path "$REPO_DIR/hooks/hooks.json" "$TARGET_DIR/hooks.json"
fi

for bin_name in "${INSTALL_BIN_FILES[@]}"; do
  link_path "$REPO_DIR/bin/$bin_name" "$TARGET_DIR/bin/$bin_name"
done
link_path "$REPO_DIR/bin/core" "$TARGET_DIR/bin/core"
link_path "$REPO_DIR/runtimes/codex/notify.py" "$TARGET_DIR/bin/notify.py"
link_global_cli "$TARGET_DIR/bin/farplane"
link_path "$REPO_DIR/hooks/evidence-mode/evidence.py" "${FARPLANE_CLI_LINK_DIR:-$HOME/.local/bin}/evidence"

for hook_name in "${INSTALL_HOOK_DIRS[@]}"; do
  link_path "$REPO_DIR/hooks/$hook_name" "$TARGET_DIR/hooks/$hook_name"
done

# Temporary links for commands cached by already-running Codex tasks.
link_path "$REPO_DIR/hooks/continuation/continuation_gate.py" "$TARGET_DIR/hooks/continuation_gate.py"
link_path "$REPO_DIR/hooks/response-length/final_response_gate.py" "$TARGET_DIR/hooks/final_response_gate.py"
link_path "$REPO_DIR/hooks/lifecycle-telemetry/farplane_console_ping.py" "$TARGET_DIR/hooks/farplane_console_ping.py"
link_path "$REPO_DIR/hooks/skill-length/skill_file_line_gate.py" "$TARGET_DIR/hooks/skill_file_line_gate.py"
link_path "$REPO_DIR/hooks/user-turn/capture_user_turn.py" "$TARGET_DIR/bin/capture_user_turn.py"

for agent_file in "$REPO_DIR"/agents/*.toml; do
  link_path "$agent_file" "$TARGET_DIR/agents/$(basename "$agent_file")"
done

install_rendered_skill_profiles

python3 "$REPO_DIR/skills/harness/scripts/install_selected_skills.py" \
  --repo "$REPO_DIR" \
  --target "$TARGET_DIR" \
  --all \
  --prune

link_path "$REPO_DIR/runtimes/codex/default.rules" "$TARGET_DIR/rules/default.rules"

render_config "" "$PROFILE_RENDER_DIR/base.config.toml"

echo "Done."
echo "Next: prefer runtime env for secrets (for example: doppler run -- farplane install); use ~/.farplane/config.toml only as a private fallback/cache."
echo "Run: farplane doctor"
echo "Hooks config is linked when hooks.json exists; Stop telemetry and the final-response length gate are active. Ticket-local QA/review owns completion."
echo "Backups (when needed) are stored under $BACKUP_ROOT"
