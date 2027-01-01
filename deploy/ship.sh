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
cp deploy/{cutover.sh,patent-reader-github.service,87-github.conf,encrypt_github.py} "$out/"
tar -C "$out" -czf - release.tgz maintenance cutover.sh lookup_smoke.py report_smoke.py patent-reader-github.service 87-github.conf encrypt_github.py | remote "sudo -n tar --no-same-owner -xzf - -C $D"
# Reuse only the already active and digest-matched catalog for this reporting rollout.
if [ "${ACTIVATE_GITHUB:-0}" = 1 ]; then
  remote "sudo -n bash -se" <<END
cd "$D"
echo "$(digest "$out/encrypt_github.py")  encrypt_github.py" |sha256sum -c -
echo "$(digest "$out/patent-reader-github.service")  patent-reader-github.service" |sha256sum -c -
echo "$(digest "$out/87-github.conf")  87-github.conf" |sha256sum -c -
active=\$(sed -n 's/^Environment=PATENT_READER_FILING_INDEX=//p' /etc/systemd/system/patent-reader.service.d/95-filings.conf)
[[ "\$active" =~ ^/opt/citedref-[0-9a-f-]+/filings.db$ ]]
echo "$index  \$active" |sha256sum -c -
cp --reflink=auto "\$active" filings.db
test ! -e /etc/systemd/system/patent-reader.service.d/87-github.conf
test ! -e /etc/systemd/system/patent-reader-github.service
test ! -e /etc/credstore.encrypted/patent-reader-github.cred
END
  echo "Waiting for dedicated production credential through protected local pipe in $out"
  mkfifo -m 600 "$out/credential"
  remote "sudo -n /usr/bin/python3 -IB $D/encrypt_github.py" <"$out/credential"
else
  gzip -1c "$catalog" |remote "sudo -n bash -c 'umask 077; gzip -dc >$D/filings.db'"
fi
remote "sudo -n bash -se" <<END
cd "$D"
echo "$archive  release.tgz" | sha256sum -c -
echo "$index  filings.db" | sha256sum -c -
echo "$(digest "$out/cutover.sh")  cutover.sh" | sha256sum -c -
echo "$(digest "$out/lookup_smoke.py")  lookup_smoke.py" | sha256sum -c -
echo "$(digest "$out/report_smoke.py")  report_smoke.py" |sha256sum -c -
chmod 644 lookup_smoke.py report_smoke.py
chgrp patent-reader filings.db
chmod 440 filings.db
mkdir -m 755 app
tar xzf release.tgz -C app
chmod -R a+rX app
cp -a /opt/patent-reader/.venv app/
systemd-run --wait --collect --working-directory="$D" --unit=citedref-$stamp /bin/bash -c 'exec bash cutover.sh $old $next $policy ${ACTIVATE_GITHUB:-0} >safe/result 2>&1'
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
