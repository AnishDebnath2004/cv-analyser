import React, { useState, useEffect } from 'react';
import {
  X,
  Settings,
  Sun,
  Moon,
  Monitor,
  ShieldCheck,
  ShieldAlert,
  Key,
  KeyRound,
  Copy,
  Check,
  CheckCircle2,
  AlertCircle,
  LogIn,
  Sparkles,
  History,
  Trash2,
  ExternalLink,
  FileText,
  RefreshCw,
  User,
  Lock,
  Eye,
  EyeOff,
  Edit3,
  Mail
} from 'lucide-react';
import { safeFetchJson } from '../utils/apiClient';

function parseQrSvgRects(dataUri) {
  if (!dataUri || typeof dataUri !== 'string') return null;
  try {
    const marker = ';base64,';
    const idx = dataUri.indexOf(marker);
    if (idx === -1) return null;
    const xml = atob(dataUri.slice(idx + marker.length));
    const vbMatch = xml.match(/viewBox=["']([^"']+)["']/i);
    const viewBox = vbMatch ? vbMatch[1] : '0 0 148 148';
    const rects = [];
    const rectRegex = /<rect\s+[^>]*?x=["'](\d+)["'][^>]*?y=["'](\d+)["'][^>]*?width=["'](\d+)["'][^>]*?height=["'](\d+)["'][^>]*?\/?>/gi;
    let m;
    while ((m = rectRegex.exec(xml)) !== null) {
      rects.push({ x: Number(m[1]), y: Number(m[2]), w: Number(m[3]), h: Number(m[4]) });
    }
    return rects.length > 0 ? { viewBox, rects } : null;
  } catch {
    return null;
  }
}

export default function SettingsModal({
  isOpen,
  initialTab = 'theme', // 'theme' | 'account' | 'mfa' | 'evaluations'
  onClose,
  themePreference = 'dark',
  resolvedTheme = 'dark',
  onThemeChange,
  currentUser,
  onUserUpdated,
  onAccountDeleted,
  onOpenAuth,
  savedEvaluations = [],
  loadingEvaluations = false,
  onLoadEvaluation,
  onDeleteEvaluation,
  onRefreshEvaluations
}) {
  const [activeTab, setActiveTab] = useState(initialTab);

  // Account profile (username edit) state
  const [editFullName, setEditFullName] = useState('');
  const [profileLoading, setProfileLoading] = useState(false);
  const [profileError, setProfileError] = useState('');
  const [profileSuccess, setProfileSuccess] = useState('');

  // Account password reset / change state
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPasswords, setShowPasswords] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [pwdError, setPwdError] = useState('');
  const [pwdSuccess, setPwdSuccess] = useState('');
  const [resetEmailLoading, setResetEmailLoading] = useState(false);
  const [resetEmailMsg, setResetEmailMsg] = useState('');

  // Account deletion confirmation state
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [deletePassword, setDeletePassword] = useState('');
  const [showDeletePassword, setShowDeletePassword] = useState(false);
  const [deleteConfirmPhrase, setDeleteConfirmPhrase] = useState('');
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [deleteError, setDeleteError] = useState('');

  // MFA setup state
  const [mfaStep, setMfaStep] = useState('idle'); // 'idle' | 'setup' | 'success'
  const [setupData, setSetupData] = useState(null);
  const [verifyCode, setVerifyCode] = useState('');
  const [mfaError, setMfaError] = useState('');
  const [mfaSuccess, setMfaSuccess] = useState('');
  const [mfaLoading, setMfaLoading] = useState(false);
  const [copiedKey, setCopiedKey] = useState(false);

  // Sync tab and reset transient fields when modal opens
  useEffect(() => {
    if (isOpen) {
      setActiveTab(initialTab);
      setEditFullName(currentUser?.full_name || '');
      setProfileError('');
      setProfileSuccess('');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setShowPasswords(false);
      setPwdError('');
      setPwdSuccess('');
      setResetEmailMsg('');
      setShowDeleteConfirm(false);
      setDeletePassword('');
      setShowDeletePassword(false);
      setDeleteConfirmPhrase('');
      setDeleteError('');
      setMfaError('');
      setMfaSuccess('');
      setMfaStep('idle');
      setVerifyCode('');
    }
  }, [isOpen, initialTab]);

  // Keep input synchronized if currentUser changes externally
  useEffect(() => {
    setEditFullName(currentUser?.full_name || '');
  }, [currentUser?.full_name]);

  if (!isOpen) return null;

  const handleSaveUsername = async (e) => {
    e.preventDefault();
    const trimmed = editFullName.trim();
    if (!trimmed) {
      setProfileError('Please enter a username / display name.');
      return;
    }
    setProfileError('');
    setProfileSuccess('');
    setProfileLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ full_name: trimmed })
      }, 'Failed to update username');
      if (data?.user && onUserUpdated) {
        onUserUpdated(data.user);
      }
      setProfileSuccess('Username updated successfully!');
    } catch (err) {
      setProfileError(err.message);
    } finally {
      setProfileLoading(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    if (!currentPassword) {
      setPwdError('Please enter your current password.');
      return;
    }
    if (newPassword.length < 6) {
      setPwdError('New password must be at least 6 characters long.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwdError('New passwords do not match.');
      return;
    }
    if (newPassword === currentPassword) {
      setPwdError('New password must be different from your current password.');
      return;
    }
    setPwdError('');
    setPwdSuccess('');
    setResetEmailMsg('');
    setPwdLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/change-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword
        })
      }, 'Failed to update password');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwdSuccess(data?.message || 'Password updated successfully!');
    } catch (err) {
      setPwdError(err.message);
    } finally {
      setPwdLoading(false);
    }
  };

  const handleSendResetEmailFromSettings = async () => {
    if (!currentUser?.email) return;
    setPwdError('');
    setPwdSuccess('');
    setResetEmailMsg('');
    setResetEmailLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: currentUser.email })
      }, 'Failed to send password reset email');
      setResetEmailMsg(data?.message || `If email delivery is configured, check ${currentUser.email} for your recovery link or code.`);
    } catch (err) {
      setPwdError(err.message);
    } finally {
      setResetEmailLoading(false);
    }
  };

  const handleDeleteAccount = async (e) => {
    e.preventDefault();
    if (!deletePassword) {
      setDeleteError('Please enter your password to confirm account deletion.');
      return;
    }
    if (deleteConfirmPhrase.trim().toUpperCase() !== 'DELETE') {
      setDeleteError('Please type "DELETE" in the confirmation box.');
      return;
    }
    setDeleteError('');
    setDeleteLoading(true);
    try {
      await safeFetchJson('/api/auth/delete-account', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          password: deletePassword,
          confirmation: deleteConfirmPhrase.trim()
        })
      }, 'Failed to delete account');

      if (onAccountDeleted) {
        onAccountDeleted();
      } else {
        if (onUserUpdated) onUserUpdated(null);
        onClose();
      }
    } catch (err) {
      setDeleteError(err.message);
    } finally {
      setDeleteLoading(false);
    }
  };

  const handleStartMfaSetup = async () => {
    setMfaError('');
    setMfaLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/mfa/setup', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        }
      }, 'Failed to initialize MFA setup');
      setSetupData(data);
      setMfaStep('setup');
    } catch (err) {
      setMfaError(err.message);
    } finally {
      setMfaLoading(false);
    }
  };

  const handleVerifyAndEnableMfa = async (e) => {
    e.preventDefault();
    if (!verifyCode.trim()) {
      setMfaError('Please enter the 6-digit code from your authenticator app.');
      return;
    }
    setMfaError('');
    setMfaLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/mfa/enable', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          secret: setupData.secret,
          code: verifyCode.trim()
        })
      }, 'Invalid verification code');
      setMfaSuccess('Two-Factor Authentication is now actively protecting your account!');
      setMfaStep('success');
      if (onUserUpdated) {
        onUserUpdated({ ...currentUser, mfa_enabled: true });
      }
    } catch (err) {
      setMfaError(err.message);
    } finally {
      setMfaLoading(false);
    }
  };

  const handleDisableMfa = async () => {
    if (!window.confirm('Are you sure you want to disable Two-Factor Authentication? Your account will be less secure.')) {
      return;
    }
    setMfaError('');
    setMfaLoading(true);
    try {
      const data = await safeFetchJson('/api/auth/mfa/disable', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        }
      }, 'Failed to disable 2FA');
      setMfaSuccess('Two-Factor Authentication has been disabled.');
      if (onUserUpdated) {
        onUserUpdated({ ...currentUser, mfa_enabled: false });
      }
      setTimeout(() => {
        setMfaStep('idle');
      }, 1000);
    } catch (err) {
      setMfaError(err.message);
    } finally {
      setMfaLoading(false);
    }
  };

  const handleCopySecretKey = () => {
    if (setupData?.secret) {
      navigator.clipboard.writeText(setupData.secret);
      setCopiedKey(true);
      setTimeout(() => setCopiedKey(false), 2000);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-content settings-modal-content"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: 660 }}
      >
        <button className="modal-close-btn" onClick={onClose} aria-label="Close modal">
          <X size={20} />
        </button>

        {/* Modal Header */}
        <div className="settings-header">
          <div className="auth-icon-badge" style={{ background: 'linear-gradient(135deg, rgba(99, 102, 241, 0.2) 0%, rgba(6, 182, 212, 0.2) 100%)' }}>
            <Settings size={26} color="var(--accent-cyan)" />
          </div>
          <h2 className="auth-title">Application Settings</h2>
          <p className="auth-subtitle">
            Edit your username, reset your password, configure your theme, manage 2FA, and access saved evaluations.
          </p>
        </div>

        {/* Tab Selection */}
        <div className="auth-tab-bar" style={{ marginBottom: 24, flexWrap: 'wrap', gap: 4 }}>
          <button
            type="button"
            className={`auth-tab-btn ${activeTab === 'theme' ? 'active' : ''}`}
            onClick={() => setActiveTab('theme')}
          >
            <Sun size={15} />
            <span>Theme</span>
          </button>
          <button
            type="button"
            className={`auth-tab-btn ${activeTab === 'account' ? 'active' : ''}`}
            onClick={() => setActiveTab('account')}
          >
            <User size={15} />
            <span>Account</span>
          </button>
          <button
            type="button"
            className={`auth-tab-btn ${activeTab === 'mfa' ? 'active' : ''}`}
            onClick={() => setActiveTab('mfa')}
          >
            <ShieldCheck size={15} />
            <span>2FA Security</span>
          </button>
          <button
            type="button"
            className={`auth-tab-btn ${activeTab === 'evaluations' ? 'active' : ''}`}
            onClick={() => {
              setActiveTab('evaluations');
              if (currentUser && onRefreshEvaluations) {
                onRefreshEvaluations();
              }
            }}
          >
            <History size={15} />
            <span>Saved Evaluations{currentUser && savedEvaluations.length > 0 ? ` (${savedEvaluations.length})` : ''}</span>
          </button>
        </div>

        {/* ========================================================= */}
        {/* TAB 1: THEME SELECTION                                   */}
        {/* ========================================================= */}
        {activeTab === 'theme' && (
          <div className="settings-section animate-fade-in">
            <div style={{ marginBottom: 16 }}>
              <h3 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: 4 }}>
                Interface Theme
              </h3>
              <p style={{ fontSize: '0.84rem', color: 'var(--text-muted)' }}>
                Choose how PathFinder is displayed on your device.
              </p>
            </div>

            <div className="theme-options-grid">
              {/* Option 1: Light */}
              <button
                type="button"
                className={`theme-card ${themePreference === 'light' ? 'active' : ''}`}
                onClick={() => onThemeChange('light')}
              >
                <div className="theme-card-icon-wrapper" style={{ background: '#fef08a', color: '#854d0e' }}>
                  <Sun size={20} />
                </div>
                <div className="theme-card-text">
                  <div className="theme-card-title">Light Mode</div>
                  <div className="theme-card-desc">Crisp white background with high contrast readability</div>
                </div>
                <div className="theme-radio-indicator">
                  {themePreference === 'light' && <div className="theme-radio-dot" />}
                </div>
              </button>

              {/* Option 2: Dark */}
              <button
                type="button"
                className={`theme-card ${themePreference === 'dark' ? 'active' : ''}`}
                onClick={() => onThemeChange('dark')}
              >
                <div className="theme-card-icon-wrapper" style={{ background: '#1e293b', color: '#38bdf8' }}>
                  <Moon size={20} />
                </div>
                <div className="theme-card-text">
                  <div className="theme-card-title">Dark Mode</div>
                  <div className="theme-card-desc">Deep dark palette with luminous cyan accents (Default)</div>
                </div>
                <div className="theme-radio-indicator">
                  {themePreference === 'dark' && <div className="theme-radio-dot" />}
                </div>
              </button>

              {/* Option 3: System Default */}
              <button
                type="button"
                className={`theme-card ${themePreference === 'system' ? 'active' : ''}`}
                onClick={() => onThemeChange('system')}
              >
                <div className="theme-card-icon-wrapper" style={{ background: 'rgba(99, 102, 241, 0.2)', color: '#818cf8' }}>
                  <Monitor size={20} />
                </div>
                <div className="theme-card-text">
                  <div className="theme-card-title">System Default</div>
                  <div className="theme-card-desc">Automatically adjusts to your device's light or dark mode</div>
                </div>
                <div className="theme-radio-indicator">
                  {themePreference === 'system' && <div className="theme-radio-dot" />}
                </div>
              </button>
            </div>

            {/* Resolved Status Bar */}
            <div style={{
              marginTop: 20,
              padding: '12px 16px',
              borderRadius: 'var(--radius-md)',
              background: 'rgba(255, 255, 255, 0.04)',
              border: '1px solid var(--border-subtle)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              fontSize: '0.82rem'
            }}>
              <span style={{ color: 'var(--text-muted)' }}>
                Active rendering mode:
              </span>
              <span style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                fontWeight: 600,
                color: resolvedTheme === 'dark' ? '#38bdf8' : '#eab308'
              }}>
                <span style={{
                  width: 7,
                  height: 7,
                  borderRadius: '50%',
                  background: resolvedTheme === 'dark' ? '#38bdf8' : '#eab308'
                }} />
                {resolvedTheme === 'dark' ? 'Dark Theme' : 'Light Theme'}
                {themePreference === 'system' && ' (Synced with OS)'}
              </span>
            </div>
          </div>
        )}

        {/* ========================================================= */}
        {/* TAB 2: ACCOUNT (USERNAME EDIT & PASSWORD RESET)          */}
        {/* ========================================================= */}
        {activeTab === 'account' && (
          <div className="settings-section animate-fade-in">
            {currentUser ? (
              <div>
                {/* Card 1: Username / Display Name Edit */}
                <div className="settings-card-panel">
                  <div className="settings-card-header">
                    <div>
                      <div className="settings-card-title">
                        <Edit3 size={16} color="var(--accent-cyan)" />
                        <span>Username / Display Name</span>
                      </div>
                      <div className="settings-card-desc">
                        Update the name shown in your profile and navigation bar.
                      </div>
                    </div>
                    <span className="settings-email-chip" title={currentUser.email}>
                      {currentUser.email}
                    </span>
                  </div>

                  {profileError && (
                    <div className="auth-alert auth-alert-error" style={{ marginBottom: 12 }}>
                      <AlertCircle size={15} />
                      <span>{profileError}</span>
                    </div>
                  )}
                  {profileSuccess && (
                    <div className="auth-alert auth-alert-success" style={{ marginBottom: 12 }}>
                      <CheckCircle2 size={15} />
                      <span>{profileSuccess}</span>
                    </div>
                  )}

                  <form onSubmit={handleSaveUsername}>
                    <div className="settings-inline-row">
                      <div className="auth-input-wrapper" style={{ flex: 1 }}>
                        <User size={16} className="auth-input-icon" />
                        <input
                          type="text"
                          className="auth-input"
                          placeholder="Enter your username or display name"
                          maxLength={120}
                          value={editFullName}
                          onChange={(e) => setEditFullName(e.target.value)}
                          required
                        />
                      </div>
                      <button
                        type="submit"
                        className="btn-primary"
                        disabled={
                          profileLoading ||
                          !editFullName.trim() ||
                          editFullName.trim() === (currentUser.full_name || '').trim()
                        }
                        style={{ whiteSpace: 'nowrap', padding: '10px 16px' }}
                      >
                        {profileLoading ? 'Saving...' : 'Save Username'}
                      </button>
                    </div>
                  </form>
                </div>

                {/* Card 2: Password Change / Reset */}
                <div className="settings-card-panel">
                  <div className="settings-card-header">
                    <div>
                      <div className="settings-card-title">
                        <KeyRound size={16} color="var(--primary)" />
                        <span>Change or Reset Password</span>
                      </div>
                      <div className="settings-card-desc">
                        Set a new password below or request a recovery email link.
                      </div>
                    </div>
                  </div>

                  {pwdError && (
                    <div className="auth-alert auth-alert-error" style={{ marginBottom: 12 }}>
                      <AlertCircle size={15} />
                      <span>{pwdError}</span>
                    </div>
                  )}
                  {pwdSuccess && (
                    <div className="auth-alert auth-alert-success" style={{ marginBottom: 12 }}>
                      <CheckCircle2 size={15} />
                      <span>{pwdSuccess}</span>
                    </div>
                  )}
                  {resetEmailMsg && (
                    <div className="auth-alert auth-alert-info" style={{ marginBottom: 12 }}>
                      <Mail size={15} style={{ flexShrink: 0 }} />
                      <span>{resetEmailMsg}</span>
                    </div>
                  )}

                  <form onSubmit={handleChangePassword} className="auth-form" style={{ gap: 12 }}>
                    <div className="auth-field">
                      <label className="auth-label">Current Password</label>
                      <div className="auth-input-wrapper">
                        <Lock size={16} className="auth-input-icon" />
                        <input
                          type={showPasswords ? 'text' : 'password'}
                          className="auth-input"
                          placeholder="Enter your current password"
                          value={currentPassword}
                          onChange={(e) => setCurrentPassword(e.target.value)}
                          required
                        />
                        <button
                          type="button"
                          className="auth-toggle-pwd"
                          onClick={() => setShowPasswords(!showPasswords)}
                          tabIndex={-1}
                        >
                          {showPasswords ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                      </div>
                    </div>

                    <div className="form-grid-2" style={{ marginBottom: 0 }}>
                      <div className="auth-field">
                        <label className="auth-label">New Password</label>
                        <div className="auth-input-wrapper">
                          <Lock size={16} className="auth-input-icon" />
                          <input
                            type={showPasswords ? 'text' : 'password'}
                            className="auth-input"
                            placeholder="At least 6 characters"
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                            required
                          />
                        </div>
                      </div>
                      <div className="auth-field">
                        <label className="auth-label">Confirm New Password</label>
                        <div className="auth-input-wrapper">
                          <Lock size={16} className="auth-input-icon" />
                          <input
                            type={showPasswords ? 'text' : 'password'}
                            className="auth-input"
                            placeholder="Re-enter new password"
                            value={confirmPassword}
                            onChange={(e) => setConfirmPassword(e.target.value)}
                            required
                          />
                        </div>
                      </div>
                    </div>

                    <button
                      type="submit"
                      className="btn-primary"
                      disabled={pwdLoading}
                      style={{ width: '100%', justifyContent: 'center', marginTop: 4 }}
                    >
                      <KeyRound size={15} />
                      <span>{pwdLoading ? 'Updating Password...' : 'Update Password'}</span>
                    </button>
                  </form>

                  <div className="settings-reset-email-box">
                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                      Forgot your current password?
                    </span>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={handleSendResetEmailFromSettings}
                      disabled={resetEmailLoading}
                      style={{ padding: '7px 12px', fontSize: '0.8rem' }}
                    >
                      <Mail size={14} />
                      <span>{resetEmailLoading ? 'Sending...' : 'Send Reset Email Link'}</span>
                    </button>
                  </div>
                </div>

                {/* Card 3: Danger Zone — Permanent Account Deletion */}
                <div className="settings-card-panel settings-danger-panel" style={{ marginBottom: 0 }}>
                  <div className="settings-card-header" style={{ marginBottom: showDeleteConfirm ? 12 : 0 }}>
                    <div>
                      <div className="settings-card-title" style={{ color: 'var(--accent-rose)' }}>
                        <Trash2 size={16} />
                        <span>Delete Account</span>
                      </div>
                      <div className="settings-card-desc">
                        Permanently erase your account, profile, 2FA settings, and all saved resume evaluations.
                      </div>
                    </div>
                    {!showDeleteConfirm && (
                      <button
                        type="button"
                        className="btn-danger-outline"
                        onClick={() => {
                          setShowDeleteConfirm(true);
                          setDeleteError('');
                          setDeletePassword('');
                          setDeleteConfirmPhrase('');
                        }}
                      >
                        <Trash2 size={14} />
                        <span>Delete Account</span>
                      </button>
                    )}
                  </div>

                  {showDeleteConfirm && (
                    <form onSubmit={handleDeleteAccount} className="auth-form animate-fade-in" style={{ gap: 12 }}>
                      <div className="auth-alert auth-alert-error" style={{ marginBottom: 2 }}>
                        <AlertCircle size={16} style={{ flexShrink: 0 }} />
                        <span>This action is permanent and cannot be undone. All your saved evaluations will be deleted.</span>
                      </div>

                      {deleteError && (
                        <div className="auth-alert auth-alert-error" style={{ marginBottom: 2 }}>
                          <AlertCircle size={15} style={{ flexShrink: 0 }} />
                          <span>{deleteError}</span>
                        </div>
                      )}

                      <div className="form-grid-2" style={{ marginBottom: 0 }}>
                        <div className="auth-field">
                          <label className="auth-label">Current Password</label>
                          <div className="auth-input-wrapper">
                            <Lock size={16} className="auth-input-icon" />
                            <input
                              type={showDeletePassword ? 'text' : 'password'}
                              className="auth-input"
                              placeholder="Confirm your password"
                              value={deletePassword}
                              onChange={(e) => setDeletePassword(e.target.value)}
                              required
                            />
                            <button
                              type="button"
                              className="auth-toggle-pwd"
                              onClick={() => setShowDeletePassword(!showDeletePassword)}
                              tabIndex={-1}
                            >
                              {showDeletePassword ? <EyeOff size={15} /> : <Eye size={15} />}
                            </button>
                          </div>
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">Type DELETE to Confirm</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="DELETE"
                            value={deleteConfirmPhrase}
                            onChange={(e) => setDeleteConfirmPhrase(e.target.value)}
                            required
                          />
                        </div>
                      </div>

                      <div style={{ display: 'flex', gap: 10 }}>
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => {
                            setShowDeleteConfirm(false);
                            setDeleteError('');
                            setDeletePassword('');
                            setDeleteConfirmPhrase('');
                          }}
                          style={{ flex: 1, justifyContent: 'center' }}
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          className="btn-danger-solid"
                          disabled={
                            deleteLoading ||
                            !deletePassword ||
                            deleteConfirmPhrase.trim().toUpperCase() !== 'DELETE'
                          }
                          style={{ flex: 2, justifyContent: 'center' }}
                        >
                          <Trash2 size={14} />
                          <span>{deleteLoading ? 'Deleting Account...' : 'Permanently Delete Account'}</span>
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              </div>
            ) : (
              <div style={{ textAlign: 'center', padding: '16px 8px' }}>
                <div className="auth-icon-badge" style={{ background: 'rgba(99, 102, 241, 0.14)', borderColor: 'rgba(99, 102, 241, 0.3)' }}>
                  <User size={26} color="var(--primary)" />
                </div>
                <h4 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: 8 }}>
                  Account & Password Recovery
                </h4>
                <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', marginBottom: 20, lineHeight: 1.5 }}>
                  Sign in to edit your username and change your password, or reset a forgotten password via email.
                </p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => {
                      onClose();
                      if (onOpenAuth) onOpenAuth('login');
                    }}
                    style={{ width: '100%', justifyContent: 'center', padding: '12px 18px' }}
                  >
                    <LogIn size={16} />
                    <span>Log In or Sign Up</span>
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      onClose();
                      if (onOpenAuth) onOpenAuth('forgot');
                    }}
                    style={{ width: '100%', justifyContent: 'center', padding: '11px 18px' }}
                  >
                    <KeyRound size={16} />
                    <span>Reset Forgotten Password</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ========================================================= */}
        {/* TAB 3: MULTI-FACTOR AUTHENTICATION (MFA)                 */}
        {/* ========================================================= */}
        {activeTab === 'mfa' && (
          <div className="settings-section animate-fade-in">
            {mfaError && (
              <div className="auth-alert auth-alert-error" style={{ marginBottom: 16 }}>
                <AlertCircle size={16} />
                <span>{mfaError}</span>
              </div>
            )}

            {mfaSuccess && (
              <div className="auth-alert auth-alert-success" style={{ marginBottom: 16 }}>
                <CheckCircle2 size={16} />
                <span>{mfaSuccess}</span>
              </div>
            )}

            {currentUser ? (
              <div>
                {/* Status Card */}
                <div style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '16px',
                  borderRadius: 'var(--radius-md)',
                  background: currentUser.mfa_enabled ? 'rgba(62, 207, 142, 0.08)' : 'rgba(245, 158, 11, 0.08)',
                  border: `1px solid ${currentUser.mfa_enabled ? 'rgba(62, 207, 142, 0.3)' : 'rgba(245, 158, 11, 0.3)'}`,
                  marginBottom: 20
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    {currentUser.mfa_enabled ? (
                      <ShieldCheck size={28} color="#3ecf8e" />
                    ) : (
                      <ShieldAlert size={28} color="#f59e0b" />
                    )}
                    <div>
                      <div style={{ fontWeight: 700, fontSize: '0.96rem', color: currentUser.mfa_enabled ? '#3ecf8e' : '#f59e0b' }}>
                        {currentUser.mfa_enabled ? '2FA is Active & Protected' : '2FA is Not Configured'}
                      </div>
                      <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                        {currentUser.mfa_enabled
                          ? `Account ${currentUser.email} requires TOTP verification`
                          : 'Standard RFC 6238 TOTP (Google Authenticator, Authy, Microsoft)'}
                      </div>
                    </div>
                  </div>
                </div>

                {currentUser.mfa_enabled && mfaStep !== 'setup' ? (
                  <div style={{ textAlign: 'center', padding: '10px 0 16px' }}>
                    <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', marginBottom: 20, lineHeight: 1.5 }}>
                      Two-Factor Authentication is currently enforced for your account. You will need your authenticator app each time you sign in.
                    </p>
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={handleDisableMfa}
                      disabled={mfaLoading}
                      style={{ color: '#ef4444', borderColor: 'rgba(239, 68, 68, 0.3)' }}
                    >
                      {mfaLoading ? 'Disabling 2FA...' : 'Disable Two-Factor Authentication'}
                    </button>
                  </div>
                ) : mfaStep === 'idle' ? (
                  <div style={{ textAlign: 'center', padding: '6px 0 16px' }}>
                    <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', marginBottom: 20, lineHeight: 1.5 }}>
                      Add an additional security layer to your profile. Every time you log in, you will be prompted for a 6-digit code.
                    </p>
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={handleStartMfaSetup}
                      disabled={mfaLoading}
                      style={{ width: '100%', justifyContent: 'center', padding: '12px 18px' }}
                    >
                      <ShieldCheck size={16} />
                      <span>{mfaLoading ? 'Generating Secret...' : 'Set Up Two-Factor Authentication'}</span>
                    </button>
                  </div>
                ) : mfaStep === 'setup' ? (
                  <div>
                    <div style={{ textAlign: 'center', marginBottom: 16 }}>
                      {(() => {
                        const parsedQr = parseQrSvgRects(setupData?.qr_preview_url);
                        return (
                          <div style={{
                            display: 'inline-block',
                            padding: 10,
                            background: '#ffffff',
                            borderRadius: 12,
                            boxShadow: '0 4px 14px rgba(0,0,0,0.2)'
                          }}>
                            {parsedQr ? (
                              <svg
                                viewBox={parsedQr.viewBox}
                                width={160}
                                height={160}
                                shapeRendering="crispEdges"
                                role="img"
                                aria-label="2FA QR Code"
                                style={{ display: 'block' }}
                              >
                                <rect width="100%" height="100%" fill="#ffffff" />
                                <g fill="#000000">
                                  {parsedQr.rects.map((r, i) => (
                                    <rect key={i} x={r.x} y={r.y} width={r.w} height={r.h} />
                                  ))}
                                </g>
                              </svg>
                            ) : (
                              <img
                                src={setupData?.qr_preview_url}
                                alt="2FA QR Code"
                                style={{ width: 160, height: 160, display: 'block', color: '#0f172a' }}
                              />
                            )}
                          </div>
                        );
                      })()}
                      <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 8 }}>
                        Scan with Google Authenticator, Microsoft Authenticator, or Authy.
                      </p>
                    </div>

                    <div style={{
                      background: 'rgba(255, 255, 255, 0.04)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 8,
                      padding: '10px 14px',
                      marginBottom: 16
                    }}>
                      <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginBottom: 4 }}>Or enter key manually:</div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                        <code style={{ fontSize: '0.88rem', color: 'var(--accent-cyan)', letterSpacing: 1.5, wordBreak: 'break-all' }}>
                          {setupData.manual_entry_key}
                        </code>
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={handleCopySecretKey}
                          style={{ padding: '4px 8px', fontSize: '0.75rem', height: 'auto' }}
                          title="Copy secret key"
                        >
                          {copiedKey ? <Check size={14} color="#3ecf8e" /> : <Copy size={14} />}
                        </button>
                      </div>
                    </div>

                    <form onSubmit={handleVerifyAndEnableMfa}>
                      <div className="auth-field" style={{ marginBottom: 16 }}>
                        <label className="auth-label">6-Digit Verification Code</label>
                        <input
                          type="text"
                          maxLength={6}
                          className="auth-input"
                          placeholder="e.g. 123456"
                          value={verifyCode}
                          onChange={(e) => setVerifyCode(e.target.value.replace(/\D/g, ''))}
                          style={{ textAlign: 'center', fontSize: '1.25rem', letterSpacing: 4, fontWeight: 700 }}
                          required
                          autoFocus
                        />
                      </div>

                      <div style={{ display: 'flex', gap: 10 }}>
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => setMfaStep('idle')}
                          style={{ flex: 1, justifyContent: 'center' }}
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          className="btn-primary"
                          disabled={mfaLoading || verifyCode.length !== 6}
                          style={{ flex: 2, justifyContent: 'center' }}
                        >
                          {mfaLoading ? 'Activating...' : 'Activate 2FA'}
                        </button>
                      </div>
                    </form>
                  </div>
                ) : (
                  <div style={{ textAlign: 'center', padding: '16px 0' }}>
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={onClose}
                      style={{ width: '100%', justifyContent: 'center' }}
                    >
                      Done
                    </button>
                  </div>
                )}
              </div>
            ) : (
              /* If User is Not Logged In */
              <div style={{ textAlign: 'center', padding: '16px 8px' }}>
                <div className="auth-icon-badge" style={{ background: 'rgba(245, 158, 11, 0.15)', borderColor: 'rgba(245, 158, 11, 0.3)' }}>
                  <ShieldAlert size={26} color="#f59e0b" />
                </div>
                <h4 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: 8 }}>
                  Sign In Required for 2FA
                </h4>
                <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', marginBottom: 20, lineHeight: 1.5 }}>
                  Two-Factor Authentication is attached to your user account and synced with Supabase. Please log in or create a free account to activate MFA.
                </p>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    onClose();
                    if (onOpenAuth) onOpenAuth('login');
                  }}
                  style={{ width: '100%', justifyContent: 'center', padding: '12px 18px' }}
                >
                  <LogIn size={16} />
                  <span>Log In or Sign Up</span>
                </button>
              </div>
            )}
          </div>
        )}

        {/* ========================================================= */}
        {/* TAB 3: SAVED RESUME EVALUATIONS                           */}
        {/* ========================================================= */}
        {activeTab === 'evaluations' && (
          <div className="settings-section animate-fade-in">
            {currentUser ? (
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
                  <div>
                    <h3 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: 2 }}>
                      Saved Resume Evaluations
                    </h3>
                    <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                      Review or remove your previously analyzed resumes.
                    </p>
                  </div>
                  {onRefreshEvaluations && (
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={onRefreshEvaluations}
                      disabled={loadingEvaluations}
                      style={{ padding: '6px 10px', fontSize: '0.78rem' }}
                      title="Refresh saved evaluations"
                    >
                      <RefreshCw size={14} className={loadingEvaluations ? 'spin-slow' : ''} />
                      <span>Refresh</span>
                    </button>
                  )}
                </div>

                {loadingEvaluations ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)', padding: '24px 0', textAlign: 'center' }}>
                    Loading your saved evaluations...
                  </div>
                ) : savedEvaluations.length === 0 ? (
                  <div style={{
                    textAlign: 'center',
                    padding: '28px 16px',
                    borderRadius: 'var(--radius-md)',
                    background: 'rgba(255, 255, 255, 0.03)',
                    border: '1px solid var(--border-subtle)'
                  }}>
                    <FileText size={26} style={{ color: 'var(--text-muted)', marginBottom: 8 }} />
                    <div style={{ fontWeight: 600, fontSize: '0.92rem', marginBottom: 4 }}>No Saved Evaluations Yet</div>
                    <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                      Upload or analyze a resume while signed in and your evaluations will be saved here automatically.
                    </p>
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 320, overflowY: 'auto', paddingRight: 4 }}>
                    {savedEvaluations.map((item) => (
                      <div
                        key={item.id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 12,
                          padding: '10px 14px',
                          borderRadius: 'var(--radius-md)',
                          background: 'rgba(255, 255, 255, 0.03)',
                          border: '1px solid var(--border-subtle)'
                        }}
                      >
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ fontWeight: 600, fontSize: '0.88rem', color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {item.candidate_name || 'Candidate'} — {item.top_match_title || item.primary_domain || 'Career Evaluation'}
                          </div>
                          <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                            {item.top_match_score ? `${Math.round(item.top_match_score)}% match` : 'Evaluated'}
                            {item.created_at ? ` · ${new Date(item.created_at).toLocaleDateString()}` : ''}
                          </div>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          {onLoadEvaluation && (
                            <button
                              type="button"
                              className="btn-secondary"
                              style={{ padding: '5px 10px', fontSize: '0.78rem' }}
                              onClick={() => {
                                onClose();
                                onLoadEvaluation(item.id);
                              }}
                            >
                              <ExternalLink size={13} />
                              <span>View</span>
                            </button>
                          )}
                          {onDeleteEvaluation && (
                            <button
                              type="button"
                              className="btn-ghost"
                              style={{ padding: '5px 8px', color: 'var(--accent-rose)' }}
                              onClick={() => onDeleteEvaluation(item.id)}
                              title="Delete saved evaluation"
                              aria-label="Delete saved evaluation"
                            >
                              <Trash2 size={14} />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div style={{ textAlign: 'center', padding: '16px 8px' }}>
                <div className="auth-icon-badge" style={{ background: 'rgba(6, 182, 212, 0.14)', borderColor: 'rgba(6, 182, 212, 0.3)' }}>
                  <History size={26} color="var(--accent-cyan)" />
                </div>
                <h4 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: 8 }}>
                  Sign In to View Saved Evaluations
                </h4>
                <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', marginBottom: 20, lineHeight: 1.5 }}>
                  Create a free account or sign in to automatically save your resume analyses and revisit them anytime.
                </p>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    onClose();
                    if (onOpenAuth) onOpenAuth('login');
                  }}
                  style={{ width: '100%', justifyContent: 'center', padding: '12px 18px' }}
                >
                  <LogIn size={16} />
                  <span>Log In or Sign Up</span>
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

