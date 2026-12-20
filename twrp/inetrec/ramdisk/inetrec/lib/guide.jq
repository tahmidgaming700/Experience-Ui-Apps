# Internet Recovery (JKM-LX2): check the recovery guide (format 1) and print parts of it.
#
#   jq -r -f guide.jq --arg base BASE_URL --arg mode check --arg sel "" --argjson slots N guide.json
#
# The same rules as scripts/inetrec/guide_contract.py (the tests check that both agree):
# format 1; title 1..80 characters; updated YYYY-MM-DD; web = the base URL; 1..24 topics with
# a unique id [a-z0-9-]{1,32}, title 1..48, summary 0..80, text 1..6000 (may hold line breaks)
# and web (a string of 1..300 characters); every string printable ASCII. Unknown keys are
# ignored, but nothing may be nested deeper than 64 levels and every number must be finite and
# at most 1e300 in size (so the phone's jq and Python read the same values). The engine checks
# the file size (96 KiB), that the file is ASCII and that it holds one JSON document before jq.
# Written without regular expressions (the static jq on the phone has no oniguruma).
#
# Modes:
#   check  "ok<TAB>updated<TAB>topics" or "bad<TAB>first problem"
#   list   one line per topic: "NN<TAB>id<TAB>title" (NN = 01, 02, ...)
#   topic  the topic $sel ("#NN": its number; else its id): id, title, the address to
#          open (its web when that is the base URL followed by [a-z0-9._#-], at most 80, no "..";
#          else the base URL), the number of text lines used, then exactly $slots text lines
#          ("" when unused), or the single line "#none" when there is no such topic.
# Text lines for TWRP: no "%" (TWRP would read "%name%" as a variable: it becomes " percent"),
# no "{@", no tabs, at most 3900 characters each (one GUI variable).

def pa: type == "string" and (explode | all(. >= 32 and . <= 126));
def panl: type == "string" and (explode | all((. >= 32 and . <= 126) or . == 10));
def inlen($lo; $hi): length >= $lo and length <= $hi;
def str($what; $lo; $hi; $nl):
  if type != "string" then "\($what) is not a string"
  elif (if $nl then panl else pa end) | not then "\($what) has characters other than printable ASCII"
  elif inlen($lo; $hi) | not then "\($what) has \(length) characters (allowed \($lo)..\($hi))"
  else empty end;
def idok: type == "string" and inlen(1; 32)
  and (explode | all((. >= 97 and . <= 122) or (. >= 48 and . <= 57) or . == 45));
def dateok: type == "string" and length == 10
  and (explode | to_entries | all(if .key == 4 or .key == 7 then .value == 45 else (.value >= 48 and .value <= 57) end));

def problems($base):
  if type != "object" then "not a JSON object"
  elif .format != 1 then "format is not 1"
  else
    (if ([paths | length] | max // 0) > 64 then "it is nested deeper than 64 levels" else empty end),
    (if any(.. | numbers; isnan or . > 1e300 or . < -1e300) then "a number is not finite or larger than 1e300"
     else empty end),
    (.title | str("title"; 1; 80; false)),
    (if .updated | dateok then empty else "updated is not YYYY-MM-DD" end),
    (if .web == $base then empty else "web is not the guide's address" end),
    (if (.topics | type) != "array" or (.topics | length) < 1 or (.topics | length) > 24
     then "topics is not a list of 1..24 topics"
     else
       (.topics | to_entries[] | (.key + 1) as $i | .value
        | if type != "object" then "topic \($i) is not an object"
          else
            (if .id | idok then empty else "topic \($i): id is not [a-z0-9-]{1,32}" end),
            (.title | str("topic \($i) title"; 1; 48; false)),
            (.summary | str("topic \($i) summary"; 0; 80; false)),
            (.text | str("topic \($i) text"; 1; 6000; true)),
            (.web | str("topic \($i) web"; 1; 300; false))
          end),
       (if [.topics[] | select(type == "object") | .id] | length != (unique | length)
        then "a topic id is used twice" else empty end)
     end)
  end;

def clean: split("\t") | join(" ") | split("%") | join(" percent") | split("{@") | join("{ @");
def rtrim: explode | until(length == 0 or .[-1] != 32; .[:-1]) | implode;
def ltrim: explode | until(length == 0 or .[0] != 32; .[1:]) | implode;
def two: tostring | if length < 2 then "0" + . else . end;

# text -> paragraphs (lists of lines); blank lines separate them
def paras: split("\n") | map(rtrim)
  | reduce .[] as $l ([[]]; if $l == "" then (if (.[-1] | length) == 0 then . else . + [[]] end)
                            else .[:-1] + [.[-1] + [$l]] end)
  | map(select(length > 0));
# the lines of one paragraph as running text: a "- " line starts a new line, others continue
def joined: reduce .[] as $l ([]; if length == 0 or ($l | startswith("- ")) then . + [$l]
                                  else .[:-1] + [.[-1] + " " + ($l | ltrim)] end);
def withsep: reduce .[] as $p ([]; if length == 0 then $p else . + [""] + $p end);
# at most $n lines: as written; else sentences of a paragraph joined; else without the blank
# lines; else the rest joined into the last line
def fit($n):
  paras as $p
  | ($p | withsep) as $s0
  | if ($s0 | length) <= $n then $s0 else
      ($p | map(joined)) as $j
      | ($j | withsep) as $s1
      | if ($s1 | length) <= $n then $s1 else
          ($j | add) as $s2
          | if ($s2 | length) <= $n then $s2 else $s2[:$n - 1] + [$s2[$n - 1:] | join(" ")] end
        end
    end;
# a line longer than 3900 characters becomes several (cut at a space when there is one)
def chunk: if length <= 3900 then . else
    (.[:3900] | rindex(" ")) as $i
    | (if $i != null and $i >= 1000 then $i else 3900 end) as $c
    | .[:$c], (.[$c:] | ltrim | chunk)
  end;
# the text as at most $n display lines (fitted to $n - 1: one long line may become two)
def layout($n): [fit($n - 1)[] | clean | chunk];
def websafe($base):
  if type == "string" and startswith($base) and index("..") == null
     and (ltrimstr($base) | length <= 80 and (explode | all((. >= 97 and . <= 122) or (. >= 48 and . <= 57)
          or . == 35 or . == 45 or . == 46 or . == 95)))
  then . else $base end;

if $mode == "check" then
  (first(problems($base)) // null) as $p
  | if $p == null then "ok\t\(.updated)\t\(.topics | length)" else "bad\t\($p)" end
elif $mode == "list" then
  .topics | to_entries[] | "\(.key + 1 | two)\t\(.value.id)\t\(.value.title | clean)"
elif $mode == "topic" then
  ($sel | startswith("#")) as $bynum
  | [.topics | to_entries[] | select(if $bynum then "#\(.key + 1 | two)" == $sel else .value.id == $sel end) | .value]
  | if length == 0 then "#none" else
      .[0] as $t | ($t.text | layout($slots)) as $lines
      | $t.id, ($t.title | clean), ($t.web | websafe($base)), ($lines | length | tostring),
        (($lines + [range($slots - ($lines | length)) | ""])[])
    end
else "#bad mode" end
