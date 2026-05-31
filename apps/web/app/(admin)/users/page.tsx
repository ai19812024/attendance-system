"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  ShieldCheck,
  KeyRound,
  Trash2,
  UserPlus,
  Eye,
  EyeOff,
  Lock,
  X,
} from "lucide-react";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Avatar } from "@/components/ui/avatar";
import {
  useUsers,
  useCreateUser,
  useDeleteUser,
  useResetUserPassword,
} from "@/lib/hooks";

const ROLES = ["admin", "teacher", "parent", "student"] as const;
const MIN_PASSWORD_LEN = 6;

type UserRow = {
  id: string;
  email: string;
  name: string;
  initials?: string;
  role: "admin" | "teacher" | "parent" | "student";
  must_change_password: boolean;
};

export default function UsersPage() {
  return (
    <div>
      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">Users</h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            Manage admins, teachers, parents, and students. Stored in <code className="font-mono">users.json</code>.
            An admin can <strong>change</strong> any user's password (including their own)
            or <strong>force a reset</strong> on next login.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-4">
        <UserList />
        <CreateUserCard />
      </div>
    </div>
  );
}

// ── User list ──────────────────────────────────────────────────────────────
function UserList() {
  const q       = useUsers();
  const del     = useDeleteUser();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [msg, setMsg]   = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [pwTarget, setPwTarget] = useState<UserRow | null>(null);

  const users = (q.data?.users ?? []) as UserRow[];

  async function onDelete(userId: string, email: string) {
    if (!confirm(`Delete user '${email}' permanently?`)) return;
    setMsg(null); setBusyId(userId);
    try {
      await del.mutateAsync(userId);
      setMsg({ tone: "ok", text: `Deleted ${email}` });
    } catch (e) {
      setMsg({ tone: "bad", text: (e as Error).message });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Roster ({users.length})</CardTitle>
          <CardSub>The last admin cannot be deleted — promote someone else first.</CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        {msg && (
          <div
            role="status"
            aria-live="polite"
            className={
              "mb-3 px-3 py-2 rounded-sm text-meta " +
              (msg.tone === "ok"
                ? "bg-success-50 text-success-700"
                : "bg-danger-50 text-danger-700")
            }
          >
            {msg.text}
          </div>
        )}

        {q.isLoading ? (
          <div className="py-8 text-center text-text-3 text-meta">Loading…</div>
        ) : users.length === 0 ? (
          <div className="py-8 text-center text-text-3 text-meta">
            <ShieldCheck className="h-6 w-6 mx-auto mb-2" />
            No users yet.
          </div>
        ) : (
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-meta">
              <thead>
                <tr className="text-left text-text-3 text-[11px] uppercase tracking-[0.05em] border-b border-border">
                  <th className="py-2 px-2 font-medium">Name</th>
                  <th className="py-2 px-2 font-medium">Email</th>
                  <th className="py-2 px-2 font-medium">Role</th>
                  <th className="py-2 px-2 font-medium">Flags</th>
                  <th className="py-2 px-2 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr
                    key={u.id}
                    className="border-b border-border last:border-b-0 hover:bg-surface-2"
                  >
                    <td className="py-2 px-2">
                      <span className="inline-flex items-center gap-2">
                        <Avatar initials={u.initials || initials(u.name)} />
                        <span className="font-medium text-text-1">{u.name || "—"}</span>
                      </span>
                    </td>
                    <td className="py-2 px-2 text-text-2 tabular">{u.email}</td>
                    <td className="py-2 px-2">
                      <Badge
                        tone={
                          u.role === "admin"
                            ? "approved"
                            : u.role === "teacher"
                            ? "brand"
                            : u.role === "parent"
                            ? "pending"
                            : "neutral"
                        }
                      >
                        {u.role}
                      </Badge>
                    </td>
                    <td className="py-2 px-2 text-text-3">
                      {u.must_change_password ? (
                        <Badge tone="pending" showDot>Must reset</Badge>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 px-2 text-right">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={busyId === u.id}
                        onClick={() => setPwTarget(u)}
                        title={`Change password for ${u.email}`}
                      >
                        <KeyRound className="h-3.5 w-3.5" />
                        Change password
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={busyId === u.id}
                        onClick={() => onDelete(u.id, u.email)}
                        title="Delete user"
                        className="text-danger-500 hover:text-danger-700 ml-1"
                        aria-label={`Delete ${u.email}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardBody>

      {pwTarget && (
        <ChangePasswordModal
          user={pwTarget}
          onClose={() => setPwTarget(null)}
          onDone={(ok, text) => {
            setMsg({ tone: ok ? "ok" : "bad", text });
            setPwTarget(null);
          }}
        />
      )}
    </Card>
  );
}

// ── Change-password modal ─────────────────────────────────────────────────
function ChangePasswordModal({
  user, onClose, onDone,
}: {
  user: UserRow;
  onClose: () => void;
  onDone: (ok: boolean, text: string) => void;
}) {
  const reset = useResetUserPassword();
  const [pw1, setPw1] = useState("");
  const [pw2, setPw2] = useState("");
  const [show, setShow] = useState(false);
  const [force, setForce] = useState(user.role !== "admin");
  const [err, setErr] = useState<string | null>(null);

  // Close on Escape; restore focus to the page on unmount.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const tooShort  = pw1.length > 0 && pw1.length < MIN_PASSWORD_LEN;
  const mismatch  = pw1.length > 0 && pw2.length > 0 && pw1 !== pw2;
  const canSubmit = pw1.length >= MIN_PASSWORD_LEN && pw1 === pw2 && !reset.isPending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    if (!canSubmit) return;
    try {
      await reset.mutateAsync({
        userId:      user.id,
        newPassword: pw1,
        forceChange: force,
      });
      onDone(true, `Password updated for ${user.email}.`);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="pw-modal-title"
      className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4"
      onClick={(e) => { if (e.currentTarget === e.target) onClose(); }}
    >
      <form
        onSubmit={submit}
        className="bg-surface border border-border rounded-xl shadow-xl w-full max-w-md p-5 space-y-4"
      >
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="pw-modal-title" className="text-h2 font-semibold text-text-1 m-0 flex items-center gap-2">
              <Lock className="h-4 w-4 text-brand-500" aria-hidden />
              Change password
            </h2>
            <p className="text-meta text-text-3 m-0 mt-1">
              <span className="font-medium text-text-2">{user.name || user.email}</span>
              <span className="mx-1.5 text-text-3/50">·</span>
              <Badge tone={user.role === "admin" ? "approved" : user.role === "teacher" ? "brand" : "neutral"}>
                {user.role}
              </Badge>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-text-3 hover:text-text-1 -mr-1 -mt-1 p-1 rounded"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <PasswordField
          id="pw1"
          label="New password"
          value={pw1}
          onChange={setPw1}
          show={show}
          onToggleShow={() => setShow((s) => !s)}
          invalid={tooShort}
          helper={
            tooShort
              ? `At least ${MIN_PASSWORD_LEN} characters required.`
              : `At least ${MIN_PASSWORD_LEN} characters. Avoid reusing passwords from other sites.`
          }
        />

        <PasswordField
          id="pw2"
          label="Confirm new password"
          value={pw2}
          onChange={setPw2}
          show={show}
          onToggleShow={() => setShow((s) => !s)}
          invalid={mismatch}
          helper={mismatch ? "Passwords don't match." : undefined}
        />

        <label className="flex items-start gap-2 text-meta text-text-2 cursor-pointer">
          <input
            type="checkbox"
            checked={force}
            onChange={(e) => setForce(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            Require <strong>{user.name || user.email}</strong> to pick a new password on next login.
            <span className="block text-text-3 text-[11px] mt-0.5">
              Recommended whenever you're issuing a temporary password (printed letter, SMS, in person).
            </span>
          </span>
        </label>

        {err && (
          <div role="alert" className="px-3 py-2 rounded-md bg-danger-50 text-danger-700 text-meta ring-1 ring-danger-500/20">
            {err}
          </div>
        )}

        <div className="flex items-center justify-end gap-2 pt-1">
          <Button type="button" variant="ghost" onClick={onClose} disabled={reset.isPending}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!canSubmit}>
            {reset.isPending ? "Updating…" : "Update password"}
          </Button>
        </div>
      </form>
    </div>
  );
}

function PasswordField({
  id, label, value, onChange, show, onToggleShow, invalid, helper,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  show: boolean;
  onToggleShow: () => void;
  invalid?: boolean;
  helper?: string;
}) {
  return (
    <label htmlFor={id} className="block">
      <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1">{label}</div>
      <div className="relative">
        <input
          id={id}
          type={show ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete="new-password"
          aria-invalid={invalid || undefined}
          className={
            "w-full pr-9 px-3 py-2 bg-bg border rounded-md text-meta " +
            "focus:outline-none focus:ring-2 focus:ring-brand-500/15 " +
            (invalid
              ? "border-danger-500 focus:border-danger-500"
              : "border-border focus:border-brand-500")
          }
        />
        <button
          type="button"
          onClick={onToggleShow}
          tabIndex={-1}
          className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-text-3 hover:text-text-1"
          aria-label={show ? "Hide password" : "Show password"}
        >
          {show ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
        </button>
      </div>
      {helper && (
        <div
          className={
            "text-[11px] mt-1 " +
            (invalid ? "text-danger-700" : "text-text-3")
          }
        >
          {helper}
        </div>
      )}
    </label>
  );
}

// ── Create user ────────────────────────────────────────────────────────────
function CreateUserCard() {
  const mut = useCreateUser();
  const [email,    setEmail]    = useState("");
  const [name,     setName]     = useState("");
  const [password, setPassword] = useState("");
  const [role,     setRole]     = useState<typeof ROLES[number]>("teacher");
  const [show,     setShow]     = useState(false);
  const [msg,      setMsg]      = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (!email.includes("@")) {
      setMsg({ tone: "bad", text: "A valid email is required." });
      return;
    }
    if (password.length < MIN_PASSWORD_LEN) {
      setMsg({ tone: "bad", text: `Password must be at least ${MIN_PASSWORD_LEN} characters.` });
      return;
    }
    mut.mutate(
      { email, name, password, role },
      {
        onSuccess: () => {
          setMsg({ tone: "ok", text: `Created ${email}` });
          setEmail(""); setName(""); setPassword(""); setRole("teacher");
        },
        onError: (e) => setMsg({ tone: "bad", text: e.message }),
      },
    );
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Add user</CardTitle>
          <CardSub>Creates an admin, teacher, parent, or student.</CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        <form onSubmit={submit} className="space-y-3">
          <Field label="Email">
            <input
              type="email" value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teacher@school.local"
              className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
            />
          </Field>
          <Field label="Full name">
            <input
              type="text" value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Jane Doe"
              className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
            />
          </Field>
          <Field label="Role">
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as typeof ROLES[number])}
              className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
            >
              {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </Field>
          <Field label="Initial password">
            <div className="relative">
              <input
                type={show ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="new-password"
                placeholder={`At least ${MIN_PASSWORD_LEN} characters`}
                className="w-full pr-9 px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
              />
              <button
                type="button"
                onClick={() => setShow((s) => !s)}
                tabIndex={-1}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-text-3 hover:text-text-1"
                aria-label={show ? "Hide password" : "Show password"}
              >
                {show ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
            </div>
          </Field>
          <Button type="submit" variant="primary" disabled={mut.isPending} className="w-full justify-center">
            <UserPlus className="h-3.5 w-3.5" />
            {mut.isPending ? "Creating…" : "Create user"}
          </Button>
          {msg && (
            <div
              role="status"
              className={"text-meta " + (msg.tone === "ok" ? "text-success-700" : "text-danger-700")}
            >
              {msg.text}
            </div>
          )}
        </form>
      </CardBody>
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1">{label}</div>
      {children}
    </label>
  );
}

function initials(name: string): string {
  const parts = (name || "").split(/\s+/).filter(Boolean);
  if (!parts.length) return "·";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}
