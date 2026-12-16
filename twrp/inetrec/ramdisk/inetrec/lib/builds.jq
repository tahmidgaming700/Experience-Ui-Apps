# Internet Recovery (JKM-LX2): turn one OTA manifest into tab-separated build lines.
#
#   jq -r -f builds.jq --arg src NAME --arg prefix URL_PREFIX --arg device jkm-lx2 manifest.json
#
# Accepts schema_version 2 (pixel-experience-jkm-lx2.json: channels hold lists of builds) and
# schema_version 1 (experience-ui-*-jkm-lx2.json: one build per channel, optional recovery_zip).
# Anything else is refused. Written without regular expressions (the static jq on the phone is
# built without oniguruma).
#
# Output, one line per build, 19 tab-separated fields, never empty ("-" = none):
#   key src channel title android size sha256 url data from_sdk exp_ui self_erasing status reason
#   changelog extra date boot_tested sdk
#   data:        keep | erase | unknown (schema 1 does not say)
#   status:      ok | refuse (refuse: shown, but cannot be installed; reason says why)
#   boot_tested: yes | no | - (the manifest's boot_tested: true only after a recorded boot)
#   sdk:         the build's own Android API level, or -
# Errors: lines starting with "#ERR<TAB>". Entries with a bad url/sha256/size are dropped with
# an #ERR line: they are never offered.

def clean: tostring | split("\t") | join(" ") | split("\n") | join(" ") | split("\r") | join(" ")
  | split("%") | join(" percent") | split("{@") | join("{ @");
def nz: if . == null or . == "" then "-" else . end;
def utf8len: explode | map(if . < 128 then 1 elif . < 2048 then 2 elif . < 65536 then 3 else 4 end) | add // 0;
# keep at most n bytes of UTF-8 (whole characters), add "..." when cut
def cap(n): if utf8len <= n then . else
  (explode | reduce .[] as $c ({out: [], len: 0};
     ($c | if . < 128 then 1 elif . < 2048 then 2 elif . < 65536 then 3 else 4 end) as $l
     | if .len + $l <= (n - 3) then {out: (.out + [$c]), len: (.len + $l)} else . end)
   | .out | implode) + "..." end;
def ishex64: type == "string" and length == 64
  and (explode | all(. as $c | ($c >= 48 and $c <= 57) or ($c >= 97 and $c <= 102)));
# URL: our release prefix, a .zip, and only characters that need no quoting anywhere
def urlok($prefix): type == "string" and startswith($prefix) and endswith(".zip") and length < 400
  and (explode | all(. as $c | ($c >= 48 and $c <= 57) or ($c >= 65 and $c <= 90) or ($c >= 97 and $c <= 122)
       or $c == 45 or $c == 46 or $c == 47 or $c == 58 or $c == 95))
  and (ltrimstr($prefix) | split("/") | length == 2 and (.[0] | length > 0) and (.[1] | length > 4)
       and (.[0] != ".." and .[0] != "." ));
def sizeok: type == "number" and . == floor and . > 0 and . < 8589934592;

def row($src; $channel; $b; $url; $sha; $size; $data; $schema):
  ($b.requires // {}) as $req
  | ([( if ($req | type) != "object" then "requires is not an object" else empty end),
      ( if ($req | type) == "object" then ($req | keys[] | select(. != "from_sdk" and . != "experience_ui")
          | "unknown requirement '\(.)'") else empty end),
      ( if ($req | type) == "object" and ($req.from_sdk != null)
           and (($req.from_sdk | type) != "array" or ($req.from_sdk | all(type == "number" and . == floor) | not))
        then "requires.from_sdk is not a list of numbers" else empty end),
      ( if ($req | type) == "object" and ($req.experience_ui != null) and (($req.experience_ui | type) != "boolean")
        then "requires.experience_ui is not true/false" else empty end),
      ( if ($b.extra_flash != null) and (($b.extra_flash | type) != "array" or ($b.extra_flash | all(type == "string") | not))
        then "extra_flash is not a list of texts" else empty end),
      ( if $schema == 2 and ($data != "keep" and $data != "erase") then "data is '\($data // "missing")', not keep/erase" else empty end),
      ( if ($b.self_erasing != null) and (($b.self_erasing | type) != "boolean") then "self_erasing is not true/false" else empty end)
     ]) as $problems
  | [ $sha, $src, $channel,
      ((if $schema == 1 then ($b.display // $b.version) else ($b.version // $b.display) end // "unnamed") | clean | cap(120)),
      (($b.android_version // "") | clean | cap(16) | nz),
      ($size | tostring), $sha, $url,
      (if $schema == 1 then "unknown" else $data end),
      (if ($req | type) == "object" and ($req.from_sdk | type) == "array" then ($req.from_sdk | map(tostring) | join(",") | nz) else "-" end),
      (if ($req | type) == "object" and ($req.experience_ui | type) == "boolean" then ($req.experience_ui | tostring) else "-" end),
      (if $b.self_erasing == true then "1" else "0" end),
      (if ($problems | length) == 0 then "ok" else "refuse" end),
      (($problems | join("; ")) | clean | cap(400) | nz),
      (($b.changelog // "") | clean | cap(3900) | nz),
      ((if ($b.extra_flash | type) == "array" then ($b.extra_flash | map(clean) | join(" | ")) else "" end) | cap(3900) | nz),
      (($b.date // "") | clean | cap(20) | nz),
      (if $b.boot_tested == true then "yes" elif $b.boot_tested == false then "no" else "-" end),
      (if ($b.sdk | type) == "number" and $b.sdk == ($b.sdk | floor) and $b.sdk > 0 and $b.sdk < 1000
       then ($b.sdk | tostring) else "-" end)
    ] | join("\t");

def entry($src; $prefix; $channel; $b; $schema):
  if ($b | type) != "object" then "#ERR\t\($src)/\($channel): entry is not an object"
  else
    (if $schema == 1 and ($b.recovery_zip | type) == "object" then
       {url: $b.recovery_zip.url, sha: $b.recovery_zip.sha256,
        size: ($b.recovery_zip.size // (if $b.recovery_zip.sha256 == $b.sha256 then $b.size else null end))}
     else {url: $b.url, sha: $b.sha256, size: $b.size} end) as $z
    | if ($z.url | urlok($prefix)) | not then "#ERR\t\($src)/\($channel): url refused (not a .zip under \($prefix))"
      elif ($z.sha | ishex64) | not then "#ERR\t\($src)/\($channel): sha256 missing or malformed"
      elif ($z.size | sizeok) | not then "#ERR\t\($src)/\($channel): size missing or not a positive integer"
      else row($src; $channel; $b; $z.url; $z.sha; $z.size; $b.data; $schema) end
  end;

if type != "object" then "#ERR\t\($src): not a JSON object"
elif .schema_version == 2 then
  if .device != $device then "#ERR\t\($src): device is '\(.device // "missing" | clean)', not \($device)"
  elif (.channels | type) != "object" then "#ERR\t\($src): no channels"
  else .channels | to_entries[] | .key as $ch
    | if (.value | type) != "array" then "#ERR\t\($src)/\($ch | clean): channel is not a list"
      else .value[] | entry($src; $prefix; ($ch | clean | cap(24)); .; 2) end
  end
elif .schema_version == 1 then
  if .target != $device then "#ERR\t\($src): target is '\(.target // "missing" | clean)', not \($device)"
  elif (.channels | type) != "object" then "#ERR\t\($src): no channels"
  else .channels | to_entries[] | entry($src; $prefix; (.key | clean | cap(24)); .value; 1) end
else "#ERR\t\($src): schema_version \(.schema_version // "missing" | clean) is not supported (1 or 2 only)"
end
