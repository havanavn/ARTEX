# Trust-gap lens

Hunt bugs at the intersection of **authorization (who may act), business value (who profits or
pays) and asymmetry (who is treated differently)**. A plain missing permission check is an IDOR —
test it, but this lens is for exploits that only exist when two or three of these meet.

## Step 0 — Map the permission model (your weapon)

Roles (guest, user, verified user, org member, org admin, support, super admin), tenants/orgs,
sharing models (link, invite, team), impersonation, API keys and their scopes, service accounts.
For each role: what it can read, write, invite, approve, pay for. Use at least two test accounts
of different roles/tenants when the task provides them (or create them if sign-up is allowed).

## Seams

**Seam 1 — access × value.** The role check is correct and the business rule is correct, but the
permitted actor can still extract value. Examples: a "member" may create invites, and each invite
gives the inviter referral credit → self-invite farming; a "seller" may set the price and also
buy → negative-price or zero-fee self-trade; support staff "view as user" can also perform payments.

**Seam 2 — value × asymmetry.** A value rule differs by caller class or channel and the attacker
picks the favourable side. Examples: discount applied on the web cart but the mobile checkout
does not re-price; trial rules per email but not per card; refund in the original currency but
credit in the current rate.

**Seam 3 — access × asymmetry.** A privileged action changes who receives in-flight value or
data. Examples: changing an org owner does not revoke the old owner's API keys; removing a member
keeps their shared links alive; transferring a resource to another org leaves the old org's
webhooks pointed at it.

**Seam 4 — three-way.** A role uses an asymmetric value rule at the expense of another user class
(an org admin downgrades the plan right after members paid seat add-ons, keeping the add-ons).

## Classic tests

- **Horizontal:** every object id with user B's session; every tenant id/header/subdomain swapped.
- **Vertical:** every admin route with a user session, with no session, with a stale session of a
  demoted user; role/permission fields in profile/update/register bodies (mass assignment).
- **Escalation chains:** can a role grant itself or an invitee a higher role? Accept an invite
  meant for another email? Re-use an invite after the inviter lost rights?
- **Confused deputy:** features that act with the server's or another user's authority on your
  input (import from URL, "send as", shared integrations, AI assistant with tools).

## Discipline

Every finding names the concrete actor (role/tenant), the authorization step it relies on, and the
concrete value or data it obtains. Use only your own test accounts; prove cross-account access by
reading/modifying **your second account's** data, never real customers' data.

## Proof fields

`seam` · `actor` · `proof`: authorization step → value/data step → asymmetric outcome, with traffic.
