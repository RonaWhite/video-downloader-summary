import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api";
import {
  confirmVerification, consumeAuthLink, getAuthStatus, getDevMailbox,
  loginAccount, logoutAccount, registerAccount, reloadIdentity,
  requestPasswordReset, requestVerification, resetPassword,
} from "../authApi";
import type { AuthStatus, DevMail } from "../authApi";

type Mode = "login" | "register" | "forgot" | "reset" | "verify";
const titles: Record<Mode, string> = {
  login: "登录账号", register: "注册账号", forgot: "找回密码", reset: "设置新密码", verify: "验证邮箱",
};
function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "操作失败，请重试。";
}

export function AccountPanel({ openSignal = 0 }: { openSignal?: number }) {
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [statusError, setStatusError] = useState("");
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [mail, setMail] = useState<DevMail[] | null>(null);
  const [mailError, setMailError] = useState("");
  const [mailBusy, setMailBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const consumed = useRef(false);
  const pending = useRef(false);

  async function refreshStatus() {
    setStatusError("");
    try { setStatus(await getAuthStatus()); }
    catch (e) { setStatusError(e instanceof ApiError && e.status === 404
      ? "账号功能尚未启用，请重启服务以启用账号；匿名下载仍可正常使用。"
      : errorMessage(e)); }
  }
  useEffect(() => { void refreshStatus(); }, []);
  useEffect(() => {
    if (consumed.current) return;
    consumed.current = true;
    const link = consumeAuthLink();
    if (link) {
      setMode(link.action === "reset" ? "reset" : "verify");
      setToken(link.token);
      setOpen(true);
    }
  }, []);
  useEffect(() => {
    // 外部（比如点「生成学习总结」）请求登录时直接开窗；0 是初值，不代表请求。
    if (openSignal > 0) setOpen(true);
  }, [openSignal]);
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) node.showModal();
    else if (!open && node.open) node.close();
  }, [open]);

  function switchMode(next: Mode) {
    setMode(next); setPassword(""); setError(""); setMessage(""); setToken("");
  }
  function close() {
    if (pending.current) return;
    setOpen(false); setPassword(""); setToken(""); setMail(null);
    setError(""); setMessage("");
    setMode("login");
  }
  async function loadMail() {
    if (mailBusy) return;
    setMailBusy(true); setMailError("");
    try {
      const result = await getDevMailbox();
      if (!result.development_mode) throw new Error("站内信箱仅在本地账号模式可用。");
      setMail(result.items);
    } catch (e) { setMailError(errorMessage(e)); }
    finally { setMailBusy(false); }
  }
  async function run(action: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(""); setMessage("");
    try { await action(); }
    catch (e) { setError(errorMessage(e)); }
    finally { pending.current = false; setBusy(false); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      if (mode === "login" || mode === "register") {
        await (mode === "login" ? loginAccount : registerAccount)(email.trim(), password);
        setPassword("");
        reloadIdentity();
      } else if (mode === "forgot") {
        const result = await requestPasswordReset(email.trim());
        setMessage(result.message || "请求已处理。请在本浏览器的站内信箱查看可用的重置记录；不会发送真实邮件。");
        if (result.development_mode) await loadMail();
      } else if (mode === "reset") {
        await resetPassword(token, password);
        setPassword(""); setToken("");
        // A reset may invalidate/rotate the session: never retain the old user's history.
        reloadIdentity();
      } else {
        await confirmVerification(token);
        setToken(""); setMode("login");
        await refreshStatus();
        setMessage("邮箱验证成功。");
        setMail(null);
      }
    });
  }
  const user = status?.user;
  const development = Boolean(status?.development_mode);
  const credentialForm = !user || mode === "reset" || mode === "verify";
  const needsEmail = mode === "login" || mode === "register" || mode === "forgot";
  const needsPassword = mode === "login" || mode === "register" || mode === "reset";

  return <>
    <button type="button" className="btn btn--ghost btn--small account-entry"
      aria-haspopup="dialog" onClick={() => setOpen(true)}>
      {user ? "我的账号" : "登录 / 注册"}
    </button>
    <dialog ref={dialog} className="account-dialog" aria-labelledby="account-title"
      onCancel={(event) => { event.preventDefault(); close(); }} onClose={close}>
      <header className="account-dialog__head">
        <h2 id="account-title">{user && !credentialForm ? "我的账号" : titles[mode]}</h2>
        <button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={close} aria-label="关闭账号窗口">关闭</button>
      </header>
      <p className="account-dev-note">
        {!status
          ? "每日免费额度与会员购买已生效。"
          : development
            ? "本地账号 · 每日免费额度与会员购买已生效，真实邮件尚未接入。不发送真实邮件，请勿使用重要账号的密码。"
            : "站内账号 · 每日免费额度与会员购买已生效。目前还没接邮件服务，所以邮箱没法验证，密码忘了也找不回。"}
      </p>
      {statusError ? <div role="alert" className="notice notice--error">{statusError}
        <button className="btn btn--quiet btn--small" onClick={() => void refreshStatus()}>重试连接</button>
      </div> : null}
      {!status && !statusError ? <p role="status">正在读取账号状态…</p> : null}
      {error ? <p role="alert" className="notice notice--error">{error}</p> : null}
      {message ? <p role="status" className="account-message">{message}</p> : null}
      {user && !credentialForm ? <section className="account-profile" aria-label="当前账号">
        <p className="account-email">{user.email}</p>
        <p>{user.email_verified ? "邮箱已验证" : development ? "邮箱未验证" : "账号已登录"}</p>
        <div className="account-actions">
          {!user.email_verified && development ? <button className="btn btn--primary" disabled={busy} onClick={() => void run(async () => {
            const result = await requestVerification();
            setMessage(result.message || "验证请求已处理；请查看站内信箱，不会发送真实邮件。");
            if (result.development_mode) await loadMail();
          })}>生成验证邮件</button> : null}
          <button className="btn btn--ghost" disabled={busy} onClick={() => void run(async () => {
            await logoutAccount(); reloadIdentity();
          })}>退出登录</button>
        </div>
      </section> : status && <>
        <form className="account-form" onSubmit={submit} aria-busy={busy}>
          <fieldset disabled={busy}>
            {needsEmail ? <label htmlFor="account-email">邮箱
              <input id="account-email" type="email" autoComplete="email" required maxLength={254}
                value={email} onChange={(e) => setEmail(e.target.value)} />
            </label> : null}
            {needsPassword ? <div className="account-password-field">
              <label htmlFor="account-password">{mode === "reset" ? "新密码" : "密码"}</label>
              <input id="account-password" type="password" required minLength={mode === "login" ? undefined : 10} maxLength={128}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                aria-describedby={mode === "login" ? undefined : "account-password-hint"}
                value={password} onChange={(e) => setPassword(e.target.value)} />
              {mode !== "login" ? <span id="account-password-hint" className="field-note">使用 10–128 位密码。</span> : null}
            </div> : null}
            {mode === "verify" ? <p>确认验证此链接对应的邮箱。链接仅使用一次。</p> : null}
            {mode === "reset" ? <p className="field-note">重置后会刷新页面，请重新登录。</p> : null}
            {(mode === "reset" || mode === "verify") && !token ? <p role="alert">缺少令牌，请从本浏览器站内信箱重新选择邮件。</p> : null}
            <button type="submit" className="btn btn--primary" disabled={busy || ((mode === "reset" || mode === "verify") && !token)}>
              {busy ? "正在提交…" : mode === "forgot" ? "生成重置邮件" : titles[mode]}
            </button>
          </fieldset>
        </form>
        <div className="account-actions">
          {mode !== "login" ? <button className="btn btn--quiet btn--small" disabled={busy} onClick={() => switchMode("login")}>返回登录</button> : <>
            <button className="btn btn--quiet btn--small" disabled={busy} onClick={() => switchMode("register")}>创建账号</button>
            {development ? <button className="btn btn--quiet btn--small" disabled={busy} onClick={() => switchMode("forgot")}>忘记密码</button> : null}
          </>}
        </div>
        <p className="field-note">登录后，会把浏览器里还没归属账号的下载记录转到你名下。要是有匿名任务正在跑，等它结束或取消后再登录。</p>
      </>}
      {status?.development_mode ? <section className="account-mailbox" aria-label="站内信箱">
        <h3>站内信箱</h3>
        <p className="field-note">仅显示当前浏览器关联的验证与重置邮件，不发送真实邮件，也不能按任意邮箱查询。</p>
        <button type="button" className="btn btn--ghost btn--small" disabled={mailBusy || busy} onClick={() => void loadMail()}>
          {mailBusy ? "读取中…" : "刷新本浏览器邮件"}
        </button>
        {mailError ? <p role="alert" className="notice notice--error">{mailError}</p> : null}
        {mail?.length === 0 ? <p role="status">本浏览器暂无邮件。</p> : null}
        <ul className="account-mail-list">{mail?.map((item) => {
          const verification = item.kind === "verify" || item.kind === "verification";
          const expired = Date.parse(item.expires_at) <= Date.now();
          return <li key={item.id}>
            <strong>{verification ? "邮箱验证" : "密码重置"}</strong>
            <span className="account-email">{item.email}</span>
            <small>有效至 {new Date(item.expires_at).toLocaleString()}{expired ? " · 已过期" : ""}</small>
            <button type="button" className="btn btn--ghost btn--small" disabled={busy || expired} onClick={() => {
              setMode(verification ? "verify" : "reset"); setToken(item.token);
              setPassword(""); setError(""); setMessage("");
            }}>{verification ? "验证此邮箱" : "重置此账号密码"}</button>
          </li>;
        })}</ul>
      </section> : null}
    </dialog>
  </>;
}
