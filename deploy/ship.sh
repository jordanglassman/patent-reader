# Sourced only after the exact release has passed staging.
test "$mode" = ship
test "$(git remote get-url --push origin)" = git@github.com:jordanglassman/patent-reader.git
[[ "$branch" == codex/* ]]
prior=$(cat "$runs/current-production.commit")
git merge-base --is-ancestor "$prior" "$commit"
test "$prior" != "$commit"
old=$(cat "$runs/current-production.manifest")
[[ "$old" =~ ^[a-f0-9]{64}$ ]]
host=${READER_HOST:?Set READER_HOST to the verified personal Lightsail IPv4 address}
[[ "$host" =~ ^[0-9.]+$ ]]
remote() {
  ssh -T -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ConnectTimeout=10 -o ServerAliveInterval=15 -o "UserKnownHostsFile=$runs/lightsail/static-host" -i "$HOME/.ssh/patent-reader-lightsail" "ubuntu@$host" "$@"
}
digest() { shasum -a 256 "$1" | awk '{print $1}'; }
next=$(tar -xOf "$out/release.tgz" deploy/release.json | shasum -a 256 | awk '{print $1}')
archive=$(digest "$out/release.tgz")
index=$(digest "$catalog")
preflight() {
  remote sudo -n bash -s -- "$old" "$(digest deploy/Caddyfile)" "$(digest deploy/patent-reader.service)" "$(digest deploy/requirements.lock)" <deploy/preflight.sh
}
preflight |tee "$out/check"
policy=$(grep -E '^policy-[0-9]+-[0-9]+-[0-9]+-[0-9]+$' "$out/check")
git push --dry-run origin "$commit:refs/heads/$branch"
stamp=$(date -u +%Y%m%d-%H%M%S)
name=citedref-$stamp-pre-${commit:0:7}-${prior:0:7}
echo "Create and verify the manual snapshot for patent-reader-02 in Ohio. Retain all existing snapshots."
echo "After confirming completion in Lightsail, enter the exact name $name"
read -r confirmed
test "$confirmed" = "$name"
echo "$confirmed" >"$out/snapshot"
clean
preflight |tee "$out/recheck"
grep -Fxq "$policy" "$out/recheck"
D=/opt/citedref-$stamp-${commit:0:7}
remote "sudo -n mkdir -m 755 $D && sudo -n mkdir -m 700 $D/safe"
sed '/^www.citedref.com {/,$d' deploy/Caddyfile >"$out/maintenance"
printf 'citedref.com, www.citedref.com {\n import private_response\n header Retry-After 60\n respond "Brief maintenance" 503\n}\n' >>"$out/maintenance"
cp deploy/cutover.sh "$out/"
tar -C "$out" -czf - release.tgz maintenance cutover.sh lookup_smoke.py | remote "sudo -n tar --no-same-owner -xzf - -C $D"
gzip -1c "$catalog" |remote "sudo -n bash -c 'umask 077; gzip -dc >$D/filings.db'"
remote "sudo -n bash -se" <<END
cd "$D"
echo "$archive  release.tgz" | sha256sum -c -
echo "$index  filings.db" | sha256sum -c -
echo "$(digest "$out/cutover.sh")  cutover.sh" | sha256sum -c -
echo "$(digest "$out/lookup_smoke.py")  lookup_smoke.py" | sha256sum -c -
chmod 644 lookup_smoke.py
chgrp patent-reader filings.db
chmod 440 filings.db
mkdir -m 755 app
tar xzf release.tgz -C app
chmod -R a+rX app
cp -a /opt/patent-reader/.venv app/
systemd-run --wait --collect --working-directory="$D" --unit=citedref-$stamp /bin/bash -c 'exec bash cutover.sh $old $next $policy >safe/result 2>&1'
grep -Fx 'Verified $next $policy' safe/verified
END
printf '%s\n' "$next" >"$out/manifest"
printf '%s\n' "$commit" >"$out/commit"
echo "$commit $next $archive $index $D $policy $name $branch" |tee "$runs/release-$stamp.txt"
cp "$runs/current-production.commit" "$out/prior.commit"
cp "$runs/current-production.manifest" "$out/prior.manifest"
cp "$out/manifest" "$runs/current-production.manifest"
cp "$out/commit" "$runs/current-production.commit"
git push origin "$commit:refs/heads/$branch"
test "$(git ls-remote "$(git remote get-url --push origin)" "refs/heads/$branch" | cut -f1)" = "$commit"
echo "Published $commit"
