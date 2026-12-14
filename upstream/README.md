# Upstream contributions

Changes from this work prepared for OpenWrt projects, each ready to send from this folder alone. Why each one is upstream material, and what isn't, is in [docs/upstream.md](../docs/upstream.md).

| Contribution | Target | Status |
|---|---|---|
| [rpcd exec crash fix](rpcd/) | openwrt/rpcd | Ready to send |
| [mkrtkweb](firmware-utils/) | openwrt/firmware-utils | Held until OpenWrt supports the A702R: it goes upstream with an RTL8197F target and the A702R image recipe that uses it |

## AI policy

rpcd and firmware-utils have no policy of their own. OpenWrt's written one is [openwrt/packages' AI_POLICY.md](https://github.com/openwrt/packages/blob/master/AI_POLICY.md), and both contributions follow it:

- [ ] The PR text says what an LLM was used for (both `pr-body.md` files end with that line).
- [ ] You add your own `Signed-off-by`, after reading the patch; a tool never does.
- [ ] No `Co-authored-by:` or other trailers naming a tool, and no links to agent sessions.
- [ ] The PR text stays short: readable in a minute, no long logs.
- [ ] Tested on a device or in a VM, and only tests that were run are claimed.
- [ ] Replies in the discussion are written by you.

## Sending

The stored patches carry the repository's noreply address as author. OpenWrt's checks flag noreply addresses (`check_noreply_email` in its `formalities.json`), so the commit is re-authored with your real address before it goes out.

```sh
git clone https://github.com/openwrt/<project>.git && cd <project>
git switch -c <branch> origin/master
git am --3way /path/to/upstream/<project>/0001-*.patch
git config user.name "<your name>"
git config user.email "<your address>"
git commit --amend -s --reset-author --no-edit   # after reading the patch
gh repo fork openwrt/<project> --remote --remote-name fork
git push fork <branch>
gh pr create --repo openwrt/<project> --base master --head <you>:<branch> --title "<title>" --body-file /path/to/upstream/<project>/pr-body.md
```

Each folder's README has the exact title, branch and base commit.
