import { useState } from 'react';
import { Download, ExternalLink, RefreshCw, ShieldCheck, SkipForward } from 'lucide-react';
import { Modal } from '@/components/ui';
import { t } from '@/i18n';
import { RichText } from '@/i18n/RichText';
import { openExternalUrl, saveConfig, updaterInstallPortable } from '@/ipc/commands';
import type { AssetKind, UpdateInfo } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { formatFileSize } from '../windowHelpers';

export interface UpdateDialogModalProps {
  open?: boolean;
  info?: UpdateInfo | null;
  onClose?: () => void;
}

function assetKindLabel(kind: AssetKind): string {
  switch (kind) {
    case 'setup':
      return t('upd.kind.setup');
    case 'portable_zip':
      return t('upd.kind.portable');
    case 'legacy_exe':
      return t('upd.kind.exe');
    case 'none':
    default:
      return t('upd.kind.manual');
  }
}

export function UpdateDialogModal({ open, info: infoProp, onClose }: UpdateDialogModalProps) {
  const activeModal = useAppStore((s) => s.activeModal);
  const setActiveModal = useAppStore((s) => s.setActiveModal);
  const storeInfo = useAppStore((s) => s.updateInfo);
  const setConfig = useAppStore((s) => s.setConfig);
  const showToast = useAppStore((s) => s.showToast);

  const info = infoProp ?? storeInfo;
  const isOpen = (open ?? activeModal === 'update') && Boolean(info);
  const [installing, setInstalling] = useState(false);
  const [progressNote, setProgressNote] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  if (!info) return null;

  const handleClose = () => {
    if (onClose) {
      onClose();
    } else {
      setActiveModal(null);
    }
  };

  const handleSkipVersion = async () => {
    try {
      const updated = await saveConfig({ skipped_version: info.latest_version });
      setConfig(updated);
      showToast(t('dash.set.upd_skipped', { ver: info.latest_version }), 'info');
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
    handleClose();
  };

  const handleInstallPortable = async () => {
    setInstalling(true);
    setErrorMsg('');
    setProgressNote(t('upd.dlg.downloading_start'));
    try {
      const res = await updaterInstallPortable();
      setProgressNote(t('upd.dlg.launching'));
      if (!res.exe_path && info.release_url) {
        showToast(t('upd.dlg.non_win_downloaded', { path: res.backup_path || info.asset_name }), 'info');
      } else {
        showToast(t('upd.dlg.launching'), 'success');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setErrorMsg(t('upd.dlg.download_err', { err: msg }));
      setProgressNote('');
    } finally {
      setInstalling(false);
    }
  };

  const canInstallPortable =
    info.install_mode === 'portable' && info.asset_kind === 'portable_zip' && Boolean(info.download_url);

  const noteLines = info.release_notes
    ? info.release_notes.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
    : [];

  return (
    <Modal
      id="update-dialog-modal"
      open={isOpen}
      onClose={handleClose}
      size="lg"
      icon={<Download size={16} />}
      title={t('upd.dlg.title', { ver: info.latest_version })}
      subtitle={t('upd.dlg.meta', {
        cur: info.current_version,
        latest: info.latest_version,
        date: info.published_at ? info.published_at.slice(0, 10) : '—',
      })}
      footer={
        <div className="w-full flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            disabled={installing}
            onClick={() => void handleSkipVersion()}
            className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-muted hover:text-text-primary cursor-pointer inline-flex items-center gap-1"
          >
            <SkipForward size={12} />
            <span>{t('upd.dlg.skip_btn')}</span>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleClose}
              className="h-7 px-3 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:text-text-primary cursor-pointer"
            >
              {t('upd.dlg.later_btn')}
            </button>

            {info.release_url ? (
              <button
                type="button"
                onClick={() => void openExternalUrl(info.release_url)}
                className="h-7 px-3 rounded border border-border-gold-dim bg-gold-bg text-[11px] font-semibold text-gold-light hover:border-border-gold-focus cursor-pointer inline-flex items-center gap-1"
              >
                <ExternalLink size={12} />
                <span>{t('upd.dlg.open_release_btn')}</span>
              </button>
            ) : null}

            {canInstallPortable ? (
              <button
                type="button"
                disabled={installing}
                onClick={() => void handleInstallPortable()}
                className="h-7 px-3.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer disabled:opacity-50 inline-flex items-center gap-1.5"
              >
                {installing ? <RefreshCw size={12} className="animate-spin" /> : <Download size={12} />}
                <span>{t('upd.dlg.install_btn')}</span>
              </button>
            ) : null}
          </div>
        </div>
      }
    >
      <div className="space-y-3">
        {/* Badges */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="px-2 py-0.5 rounded bg-gold-bg border border-border-gold text-[10px] font-bold text-gold-bright">
            {assetKindLabel(info.asset_kind)}
          </span>
          {info.asset_size > 0 ? (
            <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-semibold text-text-secondary tabular-nums">
              {formatFileSize(info.asset_size)}
            </span>
          ) : null}
          {info.sha256 ? (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-status-success-bg border border-status-success-border text-[10px] font-bold text-status-success-bright">
              <ShieldCheck size={10} />
              <span>{t('upd.dlg.sha_badge')}</span>
            </span>
          ) : null}
        </div>

        {/* Release Notes */}
        <div className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
            {t('upd.dlg.notes_hdr')}
          </h3>
          {noteLines.length === 0 ? (
            <p className="text-xs text-text-subtle italic">{t('upd.dlg.no_notes')}</p>
          ) : (
            <div className="space-y-1 text-xs text-text-secondary leading-relaxed">
              {noteLines.map((line, idx) => (
                <p key={idx}>
                  <RichText text={line} />
                </p>
              ))}
            </div>
          )}
        </div>

        {progressNote ? (
          <div className="px-3 py-2 rounded border border-status-info bg-status-info-bg text-[11px] font-semibold text-status-info-text">
            {progressNote}
          </div>
        ) : null}

        {errorMsg ? (
          <div className="px-3 py-2 rounded border border-status-error-border bg-status-error-bg text-[11px] font-semibold text-status-error-text">
            {errorMsg}
          </div>
        ) : null}
      </div>
    </Modal>
  );
}

export default UpdateDialogModal;
