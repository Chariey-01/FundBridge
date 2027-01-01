import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import type { OrganizationRole } from "../api/client.ts";
import { Button, Empty, ErrorNotice, Field, Loading, Notice, PageHead } from "../components/ui.tsx";
import { useResource } from "../lib/useResource.ts";
import { useSession } from "../session/SessionContext.tsx";

const ROLES: OrganizationRole[] = ["owner", "admin", "campaign_manager", "member"];

export function Organizations() {
  const { client, user } = useSession();
  const mine = useResource(() => (user ? client.myOrganizations() : Promise.resolve([])), [client, user]);
  const [form, setForm] = useState({ legal_name: "", display_name: "", slug: "", description: "", country_code: "KE" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await client.createOrganization({
        legal_name: form.legal_name.trim(),
        display_name: form.display_name.trim(),
        slug: form.slug.trim().toLowerCase(),
        description: form.description.trim(),
        country_code: form.country_code.trim().toUpperCase(),
      });
      setForm({ legal_name: "", display_name: "", slug: "", description: "", country_code: "KE" });
      mine.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="container">
      <PageHead eyebrow="Organizations" title="Groups, not extra user accounts">
        <p>An organization has its own profile, members and campaigns. You can belong to more than one. A campaign can still be organized by a person with no organization attached.</p>
      </PageHead>
      {!user && (
        <Notice tone="neutral" title="Sign in to manage organizations">
          <p>Organization profiles are public. Creating one, inviting members and attaching campaigns requires an account. <Link to="/signin">Sign in</Link> or <Link to="/register">create an account</Link>.</p>
        </Notice>
      )}
      {user && (
        <div className="layout-2">
          <section className="stack">
            <h2>Your organizations</h2>
            {mine.loading && !mine.data ? <Loading /> : mine.error ? <ErrorNotice error={mine.error} onRetry={mine.reload} /> : (mine.data ?? []).length === 0 ? (
              <Empty title="No organizations yet">You are not a member of an organization yet.</Empty>
            ) : (
              <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {(mine.data ?? []).map((org) => (
                  <li key={org.id} className="card">
                    <Link to={`/organizations/${org.id}`}><strong>{org.display_name}</strong></Link>
                    <p className="small muted" style={{ margin: "0.35rem 0 0" }}>{org.membership?.role} · {org.verification_status} · {org.country_code}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <form className="card form" onSubmit={create}>
            <h2>Open an organization</h2>
            <Field label="Legal name" htmlFor="legal"><input id="legal" className="input" value={form.legal_name} onChange={(e) => setForm({ ...form, legal_name: e.target.value })} required minLength={3} /></Field>
            <Field label="Public name" htmlFor="display"><input id="display" className="input" value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value, slug: form.slug || e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") })} required minLength={3} /></Field>
            <Field label="Slug" htmlFor="org-slug"><input id="org-slug" className="input" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} required /></Field>
            <Field label="Country" htmlFor="country" help="Two-letter code, for example KE"><input id="country" className="input" value={form.country_code} maxLength={2} onChange={(e) => setForm({ ...form, country_code: e.target.value.toUpperCase() })} required /></Field>
            <Field label="What the organization does" htmlFor="about"><textarea id="about" className="textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            {error != null && <ErrorNotice error={error} />}
            <Button type="submit" busy={busy} busyLabel="Saving">Create organization</Button>
          </form>
        </div>
      )}
    </div>
  );
}

export function OrganizationDetail() {
  const { id = "" } = useParams();
  const { client, user } = useSession();
  const org = useResource(() => client.getOrganization(id), [client, id]);
  const campaigns = useResource(() => client.organizationCampaigns(id), [client, id]);
  const canSeeMembers = Boolean(org.data?.membership);
  const members = useResource(() => (canSeeMembers ? client.organizationMembers(id) : Promise.resolve([])), [client, id, canSeeMembers]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<OrganizationRole>("member");
  const [reason, setReason] = useState("");
  const [internalNote, setInternalNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [note, setNote] = useState<string | null>(null);

  const membership = org.data?.membership?.role;
  const canManage = membership === "owner" || membership === "admin";
  const canReview = Boolean(user && (user.role === "reviewer" || user.role === "admin") && !membership);

  async function invite(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null); setNote(null);
    try {
      await client.addOrganizationMember(id, { email: email.trim(), role });
      setEmail("");
      setNote("Member saved. They keep their own FundBridge account.");
      members.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function review(decision: "verify" | "reject") {
    setBusy(true); setError(null); setNote(null);
    try {
      await client.reviewOrganization(id, decision, { reason, internal_note: internalNote });
      setNote(decision === "verify" ? "Organization marked verified." : "Organization marked rejected.");
      org.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (org.loading && !org.data) return <div className="container section"><Loading label="Loading organization" /></div>;
  if (org.error || !org.data) return <div className="container section"><ErrorNotice error={org.error} onRetry={org.reload} /></div>;
  const current = org.data;

  return (
    <div className="container">
      <PageHead eyebrow={`${current.country_code} · ${current.verification_status}`} title={current.display_name}>
        <p>{current.legal_name}. {current.description || "No public description yet."} An organization campaign is public only while verification is exactly verified. A later rejection takes it off the public site. Existing donations are not reversed.</p>
      </PageHead>
      {current.rejection_reason && <Notice tone="failure" title="Verification was rejected" testId="org-public-reason"><p>{current.rejection_reason}</p></Notice>}
      {current.internal_review_note && <Notice tone="neutral" title="Internal review note" testId="org-internal-note"><p>{current.internal_review_note}</p></Notice>}
      {note && <Notice tone="success" title={note} />}
      {error != null && <ErrorNotice error={error} />}
      <div className="layout-2">
        <section className="stack">
          <h2>Published campaigns</h2>
          {campaigns.loading && !campaigns.data ? <Loading /> : (campaigns.data ?? []).length === 0 ? <Empty title="No published campaigns">Campaigns appear here after a reviewer publishes them.</Empty> : (
            <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
              {(campaigns.data ?? []).map((campaign) => (
                <li key={campaign.id} className="card"><Link to={`/campaigns/${campaign.id}`}>{campaign.title}</Link></li>
              ))}
            </ul>
          )}
          {canSeeMembers && (
            <>
              <h2>Members</h2>
              {members.loading && !members.data ? <Loading /> : (
                <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
                  {(members.data ?? []).map((member, index) => (
                    <li key={member.user_id ?? `${member.role}-${index}`} className="card" data-testid="org-member">{member.email ?? "Member"} <span className="small muted">· {member.role}</span></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
        <aside className="stack">
          {canManage && (
            <form className="card form" onSubmit={invite}>
              <h2>Add a member</h2>
              <p className="small muted">Use the email on their existing FundBridge account. This does not create a user, and it does not change their platform role.</p>
              <Field label="Email" htmlFor="member-email"><input id="member-email" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
              <Field label="Organization role" htmlFor="member-role">
                <select id="member-role" className="select" value={role} onChange={(e) => setRole(e.target.value as OrganizationRole)}>
                  {ROLES.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </Field>
              <Button type="submit" busy={busy} busyLabel="Saving">Save member</Button>
            </form>
          )}
          {canReview && (
            <form className="card form" onSubmit={(e) => e.preventDefault()}>
              <h2>Verification</h2>
              <p className="small muted">Reviewers cannot verify an organization they belong to. Verification does not approve campaigns or release funds.</p>
              <Field label="Public explanation" htmlFor="reject-reason" help="Shown on the organization profile. Required only when rejecting.">
                <textarea id="reject-reason" className="textarea" value={reason} onChange={(e) => setReason(e.target.value)} />
              </Field>
              <Field label="Internal note" htmlFor="internal-note" help="Reviewers only. Not shown to members or the public.">
                <textarea id="internal-note" className="textarea" value={internalNote} onChange={(e) => setInternalNote(e.target.value)} />
              </Field>
              <div className="row">
                <Button type="button" busy={busy} onClick={() => review("verify")}>Verify</Button>
                <Button type="button" busy={busy} onClick={() => review("reject")}>Reject</Button>
              </div>
            </form>
          )}
          {membership && (user?.role === "creator" || user?.role === "admin") && (membership === "owner" || membership === "admin" || membership === "campaign_manager") && (
            <p className="small">To raise funds for this organization, <Link to="/creator/new">start a campaign</Link> and choose it there.</p>
          )}
        </aside>
      </div>
    </div>
  );
}
