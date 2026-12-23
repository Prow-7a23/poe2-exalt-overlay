import { useEffect, useState } from 'react';
import { RefreshCw, ShieldCheck, Sparkles, Wrench } from 'lucide-react';
import { Modal } from '@/components/ui';
import { t, type LanguageCode } from '@/i18n';
import { RichText } from '@/i18n/RichText';
import { getChangelog, saveConfig, updaterCheck } from '@/ipc/commands';
import type { ChangelogEntry } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

export interface WhatsNewModalProps {
  open?: boolean;
  onClose?: () => void;
}

function pickTitle(map: Record<string, string>, lang: LanguageCode): string {
  return map[lang] ?? map['en'] ?? map['tr'] ?? map['zh'] ?? '';
}

function pickList(map: Record<string, string[]>, lang: LanguageCode): string[] {
  return map[lang] ?? map['en'] ?? map['tr'] ?? map['zh'] ?? [];
}

export function WhatsNewModal({ open, onClose }: WhatsNewModalProps) {
  const activeModal = useAppStore((s) => s.activeModal);
  const setActiveModal = useAppStore((s) => s.setActiveModal);
  const appInfo = useAppStore((s) => s.appInfo);
  const config = useAppStore((s) => s.config);
  const setConfig = useAppStore((s) => s.setConfig);
  const language = useAppStore((s) => s.language);
  const setUpdateStatus = useAppStore((s) => s.setUpdateStatus);
  const showToast = useAppStore((s) => s.showToast);

  const isOpen = open ?? activeModal === 'whats-new';
  const [entries, setEntries] = useState<ChangelogEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [checking, setChecking] = useState(false);
  const [showOnUpdate, setShowOnUpdate] = useState<boolean>(config?.show_whats_new ?? true);

  useEffect(() => {
    if (config?.show_whats_new !== undefined) {
      setShowOnUpdate(config.show_whats_new);
    }
  }, [config?.show_whats_new]);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    setLoading(true);
    void getChangelog()
      .then((list) => {
        if (active) setEntries(list);
      })
      .catch(() => {
        if (active) setEntries([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [isOpen]);

  const handleClose = () => {
    if (appInfo?.version && config?.last_seen_version !== appInfo.version) {
      void saveConfig({ last_seen_version: appInfo.version })
        .then((updated) => setConfig(updated))
        .catch(() => undefined);
    }
    if (onClose) {
      onClose();
    } else {
      setActiveModal(null);
    }
  };

  const handleToggleShowOnUpdate = (checked: boolean) => {
    setShowOnUpdate(checked);
    void saveConfig({ show_whats_new: checked })
      .then((updated) => setConfig(updated))
      .catch(() => undefined);
  };

  const handleCheckUpdates = async () => {
    setChecking(true);
    try {
      const res = await updaterCheck(true);
      setUpdateStatus(res);
      if (res.status === 'update_available' && res.info) {
        showToast(t('dash.set.upd_available', { ver: res.info.latest_version }), 'info');
        setActiveModal('update');
      } else if (res.status === 'error') {
        showToast(t('dash.set.upd_error', { err: res.error }), 'error');
      } else {
        showToast(t('dash.set.upd_up_to_date', { ver: appInfo?.version ?? '—' }), 'success');
      }
    } catch (err) {
      showToast(t('dash.set.upd_error', { err: err instanceof Error ? err.message : String(err) }), 'error');
    } finally {
      setChecking(false);
    }
  };

  const version = appInfo?.version ?? entries[0]?.version ?? '2.0.0';

  return (
    <Modal
      id="whats-new-modal"
      open={isOpen}
      onClose={handleClose}
      size="lg"
      icon={<Sparkles size={16} />}
      title={t('whatsnew.title', { ver: version })}
      subtitle={t('whatsnew.subtitle', { ver: version })}
      footer={
        <div className="w-full flex flex-wrap items-center justify-between gap-2">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer">
            <input
              type="checkbox"
              checked={showOnUpdate}
              onChange={(e) => handleToggleShowOnUpdate(e.target.checked)}
              className="accent-[#e6b84c] cursor-pointer"
            />
            <span>{t('whatsnew.show_chk')}</span>
          </label>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={checking}
              onClick={() => void handleCheckUpdates()}
              className="h-7 px-3 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer disabled:opacity-50 inline-flex items-center gap-1.5"
            >
              <RefreshCw size={12} className={checking ? 'animate-spin' : ''} />
              <span>{t('whatsnew.check_btn')}</span>
            </button>

            <button
              type="button"
              onClick={handleClose}
              className="h-7 px-3.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer"
            >
              {t('whatsnew.ok_btn')}
            </button>
          </div>
        </div>
      }
    >
      <div className="space-y-3">
        {appInfo?.updated_from ? (
          <div className="px-3 py-2 rounded-md border border-status-success-border bg-status-success-bg text-[11px] font-semibold text-status-success-bright">
            {t('whatsnew.updated_banner', { prev: appInfo.updated_from, cur: version })}
          </div>
        ) : null}

        {loading ? (
          <div className="py-8 text-center text-xs text-text-muted">{t('dash.ticker.loading')}</div>
        ) : entries.length === 0 ? (
          <div className="py-8 text-center text-xs text-text-muted">{t('upd.dlg.no_notes')}</div>
        ) : (
          <div className="space-y-3">
            {entries.map((entry) => {
              const title = pickTitle(entry.title, language);
              const features = pickList(entry.features, language);
              const fixes = pickList(entry.fixes, language);
              const security = pickList(entry.security, language);

              return (
                <article
                  key={entry.version}
                  className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-border-subtle">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-gold-bg border border-border-gold text-[10px] font-extrabold text-gold-bright font-mono">
                        v{entry.version}
                      </span>
                      {title ? (
                        <h3 className="text-xs font-bold text-text-primary">
                          <RichText text={title} />
                        </h3>
                      ) : null}
                    </div>
                    {entry.date ? (
                      <span className="text-[10px] text-text-muted font-mono tabular-nums">
                        {entry.date}
                      </span>
                    ) : null}
                  </div>

                  {features.length > 0 ? (
                    <div className="space-y-1">
                      <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-gold-bg/70 border border-border-gold-dim text-[9px] font-bold uppercase tracking-wider text-gold-light">
                        <Sparkles size={9} />
                        <span>Features</span>
                      </div>
                      <ul className="space-y-1 text-[11px] text-text-secondary list-disc pl-4">
                        {features.map((line, i) => (
                          <li key={i}>
                            <RichText text={line} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {fixes.length > 0 ? (
                    <div className="space-y-1">
                      <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-status-info-bg border border-status-info text-[9px] font-bold uppercase tracking-wider text-status-info-text">
                        <Wrench size={9} />
                        <span>Fixes</span>
                      </div>
                      <ul className="space-y-1 text-[11px] text-text-secondary list-disc pl-4">
                        {fixes.map((line, i) => (
                          <li key={i}>
                            <RichText text={line} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {security.length > 0 ? (
                    <div className="space-y-1">
                      <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-status-success-bg border border-status-success-border text-[9px] font-bold uppercase tracking-wider text-status-success-bright">
                        <ShieldCheck size={9} />
                        <span>Security</span>
                      </div>
                      <ul className="space-y-1 text-[11px] text-text-secondary list-disc pl-4">
                        {security.map((line, i) => (
                          <li key={i}>
                            <RichText text={line} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </div>
    </Modal>
  );
}

export default WhatsNewModal;
