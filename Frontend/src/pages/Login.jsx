import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { useAuth } from "../context/AuthContext";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function getInputStyle(hasError, extraPaddingRight = false) {
  return {
    width: "100%",
    padding: extraPaddingRight ? "11px 40px 11px 12px" : "11px 12px",
    borderRadius: "8px",
    border: `1px solid ${hasError ? "#ef4444" : "#334155"}`,
    background: "#0f172a",
    color: "#ffffff",
    fontSize: "14px",
    boxSizing: "border-box",
    outline: "none",
  };
}

function PasswordInput({
  id,
  placeholder,
  value,
  onChange,
  onBlur,
  show,
  onToggleShow,
  disabled,
  error,
  autoComplete,
}) {
  return (
    <div>
      <div style={{ position: "relative" }}>
        <input
          id={id}
          type={show ? "text" : "password"}
          placeholder={placeholder}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          disabled={disabled}
          autoComplete={autoComplete}
          aria-invalid={Boolean(error)}
          style={getInputStyle(Boolean(error), true)}
        />
        <button
          type="button"
          onClick={onToggleShow}
          disabled={disabled}
          aria-label={show ? "Hide password" : "Show password"}
          aria-pressed={show}
          style={{
            position: "absolute",
            right: "10px",
            top: "50%",
            transform: "translateY(-50%)",
            background: "transparent",
            border: "none",
            padding: "4px",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            color: "#94a3b8",
            cursor: disabled ? "not-allowed" : "pointer",
          }}
        >
          {show ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </div>
      {error && (
        <p style={{ color: "#f87171", fontSize: "12px", margin: "5px 0 0 2px" }}>
          {error}
        </p>
      )}
    </div>
  );
}

function validateAuthFields({ mode, fullName, email, password, confirmPassword }) {
  const errors = {};
  const trimmedEmail = email.trim();
  const trimmedName = fullName.trim();

  if (mode === "register" && trimmedName && trimmedName.length < 2) {
    errors.fullName = "Full name must be at least 2 characters.";
  }

  if (!trimmedEmail) {
    errors.email = "Email address is required.";
  } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
    errors.email = "Please enter a valid email address.";
  }

  if (!password) {
    errors.password = "Password is required.";
  } else if (mode === "register") {
    if (!password.trim()) {
      errors.password = "Password cannot be blank spaces.";
    } else if (password.length < 6) {
      errors.password = "Password must be at least 6 characters.";
    }
  }

  if (mode === "register") {
    if (!confirmPassword) {
      errors.confirmPassword = "Please confirm your password.";
    } else if (confirmPassword !== password) {
      errors.confirmPassword = "Passwords do not match.";
    }
  }

  return errors;
}

export default function Login() {
  const {
    authStatus,
    signInWithPassword,
    registerWithPassword,
    signInWithGoogle,
  } = useAuth();

  const [mode, setMode] = useState("login"); // "login" | "register"
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [touched, setTouched] = useState({});
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSigningInGoogle, setIsSigningInGoogle] = useState(false);
  const [error, setError] = useState("");

  const supabaseUnavailable =
    authStatus && authStatus.supabase_configured && !authStatus.supabase_available;
  const canUseGoogle = authStatus?.supabase_available === true;

  const allErrors = validateAuthFields({
    mode,
    fullName,
    email,
    password,
    confirmPassword,
  });

  function fieldError(name) {
    return submitAttempted || touched[name] ? allErrors[name] || "" : "";
  }

  function handleModeSwitch(nextMode) {
    setMode(nextMode);
    setConfirmPassword("");
    setShowPassword(false);
    setShowConfirmPassword(false);
    setTouched({});
    setSubmitAttempted(false);
    setError("");
  }

  function handleBlur(field) {
    setTouched((prev) => ({ ...prev, [field]: true }));
  }

  async function handleLocalSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitAttempted(true);

    const validationErrors = validateAuthFields({
      mode,
      fullName,
      email,
      password,
      confirmPassword,
    });
    if (Object.keys(validationErrors).length > 0) {
      return;
    }

    setIsSubmitting(true);
    const result =
      mode === "register"
        ? await registerWithPassword(email.trim(), password, fullName.trim())
        : await signInWithPassword(email.trim(), password);

    if (result?.error) {
      setError(result.error.message || "Authentication failed.");
      setIsSubmitting(false);
    }
  }

  async function handleGoogleLogin() {
    setIsSigningInGoogle(true);
    setError("");

    const { error: googleError } = await signInWithGoogle();

    if (googleError) {
      setError(googleError.message);
      setIsSigningInGoogle(false);
    }
  }

  const passwordHasMinLength = password.length >= 6;
  const passwordsMatch = Boolean(confirmPassword) && confirmPassword === password;

  return (
    <div style={{
      minHeight: "100vh",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      background: "#0f172a",
      color: "#ffffff",
      fontFamily: "Arial, sans-serif",
      padding: "20px"
    }}>
      <div style={{
        width: "100%",
        maxWidth: "430px",
        padding: "36px",
        background: "#1e293b",
        border: "1px solid #334155",
        borderRadius: "16px"
      }}>
        <div style={{ textAlign: "center", marginBottom: "22px" }}>
          <h1 style={{ margin: "0 0 8px 0", fontSize: "24px" }}>
            FinResearch AI
          </h1>
          <p style={{ color: "#94a3b8", margin: 0, fontSize: "14px" }}>
            Sign in to access your research workspace.
          </p>
        </div>

        {supabaseUnavailable && (
          <div style={{
            background: "rgba(245, 158, 11, 0.12)",
            border: "1px solid rgba(245, 158, 11, 0.4)",
            borderRadius: "8px",
            padding: "10px 12px",
            marginBottom: "18px",
            color: "#fcd34d",
            fontSize: "12px",
            lineHeight: "1.45"
          }}>
            Supabase project is paused or unreachable. Using local workspace authentication and SQLite storage.
          </div>
        )}

        <div style={{
          display: "flex",
          gap: "8px",
          marginBottom: "18px",
          background: "#0f172a",
          padding: "4px",
          borderRadius: "8px"
        }}>
          <button
            type="button"
            onClick={() => handleModeSwitch("login")}
            style={{
              flex: 1,
              padding: "8px",
              borderRadius: "6px",
              border: "none",
              background: mode === "login" ? "#334155" : "transparent",
              color: mode === "login" ? "#ffffff" : "#94a3b8",
              fontSize: "13px",
              fontWeight: "600",
              cursor: "pointer"
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => handleModeSwitch("register")}
            style={{
              flex: 1,
              padding: "8px",
              borderRadius: "6px",
              border: "none",
              background: mode === "register" ? "#334155" : "transparent",
              color: mode === "register" ? "#ffffff" : "#94a3b8",
              fontSize: "13px",
              fontWeight: "600",
              cursor: "pointer"
            }}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleLocalSubmit} noValidate style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
          {mode === "register" && (
            <div>
              <input
                type="text"
                placeholder="Full name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                onBlur={() => handleBlur("fullName")}
                disabled={isSubmitting}
                autoComplete="name"
                aria-invalid={Boolean(fieldError("fullName"))}
                style={getInputStyle(Boolean(fieldError("fullName")))}
              />
              {fieldError("fullName") && (
                <p style={{ color: "#f87171", fontSize: "12px", margin: "5px 0 0 2px" }}>
                  {fieldError("fullName")}
                </p>
              )}
            </div>
          )}

          <div>
            <input
              type="email"
              placeholder="Email address"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              onBlur={() => handleBlur("email")}
              disabled={isSubmitting}
              autoComplete="email"
              aria-invalid={Boolean(fieldError("email"))}
              style={getInputStyle(Boolean(fieldError("email")))}
            />
            {fieldError("email") && (
              <p style={{ color: "#f87171", fontSize: "12px", margin: "5px 0 0 2px" }}>
                {fieldError("email")}
              </p>
            )}
          </div>

          <PasswordInput
            id="auth-password"
            placeholder={mode === "register" ? "Password (min 6 characters)" : "Password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onBlur={() => handleBlur("password")}
            show={showPassword}
            onToggleShow={() => setShowPassword((prev) => !prev)}
            disabled={isSubmitting}
            error={fieldError("password")}
            autoComplete={mode === "register" ? "new-password" : "current-password"}
          />

          {mode === "register" && (
            <>
              <PasswordInput
                id="auth-confirm-password"
                placeholder="Confirm password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                onBlur={() => handleBlur("confirmPassword")}
                show={showConfirmPassword}
                onToggleShow={() => setShowConfirmPassword((prev) => !prev)}
                disabled={isSubmitting}
                error={fieldError("confirmPassword")}
                autoComplete="new-password"
              />

              <div style={{
                display: "flex",
                justifyContent: "space-between",
                fontSize: "11px",
                color: "#94a3b8",
                padding: "0 2px"
              }}>
                <span style={{ color: passwordHasMinLength ? "#34d399" : "#94a3b8" }}>
                  {passwordHasMinLength ? "✓" : "•"} At least 6 characters
                </span>
                <span style={{ color: passwordsMatch ? "#34d399" : "#94a3b8" }}>
                  {passwordsMatch ? "✓ Passwords match" : "• Passwords must match"}
                </span>
              </div>
            </>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            style={{
              width: "100%",
              padding: "12px",
              marginTop: "4px",
              borderRadius: "8px",
              border: "none",
              background: "#14b8a6",
              color: "#0f172a",
              fontSize: "14px",
              fontWeight: "700",
              cursor: isSubmitting ? "not-allowed" : "pointer",
              opacity: isSubmitting ? 0.7 : 1
            }}
          >
            {isSubmitting
              ? "Authenticating..."
              : mode === "register"
              ? "Create Local Account"
              : "Sign In"}
          </button>
        </form>

        {canUseGoogle && (
          <>
            <div style={{
              display: "flex",
              alignItems: "center",
              gap: "10px",
              margin: "18px 0"
            }}>
              <div style={{ flex: 1, height: "1px", background: "#334155" }} />
              <span style={{ color: "#64748b", fontSize: "12px" }}>or</span>
              <div style={{ flex: 1, height: "1px", background: "#334155" }} />
            </div>

            <button
              onClick={handleGoogleLogin}
              disabled={isSigningInGoogle}
              style={{
                width: "100%",
                padding: "12px",
                borderRadius: "8px",
                border: "none",
                background: "#ffffff",
                color: "#1e293b",
                fontSize: "14px",
                fontWeight: "600",
                cursor: isSigningInGoogle ? "not-allowed" : "pointer",
                opacity: isSigningInGoogle ? 0.7 : 1
              }}
            >
              {isSigningInGoogle ? "Redirecting..." : "Continue with Google"}
            </button>
          </>
        )}

        {error && (
          <p style={{ color: "#f87171", marginTop: "14px", fontSize: "13px", textAlign: "center" }}>
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
