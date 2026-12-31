import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Download,
  Edit3,
  Link2,
  Loader2,
  Plus,
  RotateCcw,
  Save,
  ScrollText,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../api';
import { diffTokensLcs } from '../utils/lcsDiff';
import { ConfirmModal } from './ConfirmModal';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';
import type {
  ChurchProfile,
  DocumentItem,
  MeetingAgendaItem,
  MeetingQuorumAudit,
  MeetingRecord,
  OcrCleanReport,
  RegulationDiffResponse,
  ResolutionLedgerItem,
} from '../types';

interface AdminOsModalProps {
  notebookId: string;
  isAdmin: boolean;
  documents: DocumentItem[];
  churchProfile: ChurchProfile | null;
  onProfileUpdated: (p: ChurchProfile) => void;
  onDocumentsUpdated: () => void;
  onClose: () => void;
}

type OsTab = 'meetings' | 'resolutions' | 'diff' | 'profile';

export const AdminOsModal: React.FC<AdminOsModalProps> = ({
  notebookId,
  isAdmin,
  documents,
  churchProfile,
  onProfileUpdated,
  onDocumentsUpdated,
  onClose,
}) => {
  const [tab, setTab] = useState<OsTab>('meetings');
  const [notice, setNotice] = useState('');
  const [err, setErr] = useState('');

  const [meetings, setMeetings] = useState<MeetingRecord[]>([]);
  const [mType, setMType] = useState('당회');
  const [mTitle, setMTitle] = useState('');
  const [mDate, setMDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [mLocation, setMLocation] = useState('당회실');
  const [mChair, setMChair] = useState('당회장');
  const [mSec, setMSec] = useState('서기');
  const [mTotal, setMTotal] = useState(12);
  const [mPresent, setMPresent] = useState(9);
  const [mProxy, setMProxy] = useState(0);
  const [mResKind, setMResKind] = useState<'general' | 'officer_election' | 'bylaw_amendment'>('general');
  const [mAgenda, setMAgenda] = useState<MeetingAgendaItem[]>([
    { title: '', result: '가결', summary: '', resolution: '' },
  ]);
  const [mNotes, setMNotes] = useState('');
  const [liveAudit, setLiveAudit] = useState<MeetingQuorumAudit | null>(null);
  const [savingMeeting, setSavingMeeting] = useState(false);
  const [editingMeetingId, setEditingMeetingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<MeetingRecord | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    title: string;
    description: string;
    confirmLabel: string;
    tone: 'warning' | 'danger';
    action: () => Promise<void>;
  } | null>(null);
  const bodyScrollRef = useRef<HTMLDivElement>(null);

  const [oldDocId, setOldDocId] = useState(documents[0]?.id || '');
  const [newDocId, setNewDocId] = useState(documents[1]?.id || documents[0]?.id || '');

  useEffect(() => {
    if (documents.length === 0) {
      setOldDocId('');
      setNewDocId('');
      return;
    }
    if (!documents.some((d) => d.id === oldDocId)) setOldDocId(documents[0].id);
    if (!documents.some((d) => d.id === newDocId)) {
      setNewDocId(documents[1]?.id || documents[0].id);
    }
  }, [documents, oldDocId, newDocId]);
  const [diffRes, setDiffRes] = useState<RegulationDiffResponse | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);

  // Flagship #2: Living Resolution Ledger
  const [resolutions, setResolutions] = useState<ResolutionLedgerItem[]>([]);
  const [resLoading, setResLoading] = useState(false);
  const [supersedeMap, setSupersedeMap] = useState<Record<string, string>>({});

  const [prof, setProf] = useState<ChurchProfile>(
    churchProfile || {
      church_name: '우리 교회',
      app_title: 'LEXIA (렉시아)',
      denomination: '대한예수교장로회',
      short_mark: 'LEXIA',
      primary_color: '#0f4c81',
      tagline: '말씀·텍스트(Lexis) + 공간(-ia) — 문서와 책에서 지혜를 길어 올리는 지능형 작업실',
      hierarchy: [],
      departments: [],
      approval_slots: ['담당자', '부장', '지도교역자', '당회장'],
      discipleship_tracks: [],
    }
  );
  const [deptText, setDeptText] = useState((churchProfile?.departments || []).join(', '));
  const [slotsText, setSlotsText] = useState((churchProfile?.approval_slots || []).join(', '));
  const [tracksText, setTracksText] = useState((churchProfile?.discipleship_tracks || []).join(', '));
  const [savingProf, setSavingProf] = useState(false);
  const [ocrLoading, setOcrLoading] = useState(false);
  const [ocrReports, setOcrReports] = useState<OcrCleanReport[]>([]);

  const flash = (msg: string) => {
    setNotice(msg);
    setErr('');
    window.setTimeout(() => setNotice((c) => (c === msg ? '' : c)), 3500);
  };

  const loadMeetings = useCallback(async () => {
    try {
      const res = await api.listMeetings();
      setMeetings(res.meetings || []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '회의록을 불러오지 못했습니다.');
    }
  }, []);

  useEffect(() => {
    void loadMeetings();
  }, [loadMeetings]);

  const loadResolutions = useCallback(async () => {
    setResLoading(true);
    try {
      const res = await api.listResolutionLedger();
      setResolutions(res.resolutions || []);
    } catch {
      setResolutions([]);
    } finally {
      setResLoading(false);
    }
  }, []);

  useEffect(() => {
    if (tab === 'resolutions') {
      void loadResolutions();
    }
  }, [tab, loadResolutions]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !deleteTarget) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, deleteTarget]);

  useEffect(() => {
    if (churchProfile) {
      setProf(churchProfile);
      setDeptText((churchProfile.departments || []).join(', '));
      setSlotsText((churchProfile.approval_slots || []).join(', '));
      setTracksText((churchProfile.discipleship_tracks || []).join(', '));
    }
  }, [churchProfile]);

  const handleRunQuorumAudit = async () => {
    try {
      const res = await api.auditMeetingQuorum({
        meeting_type: mType,
        total_members: mTotal,
        present_members: mPresent,
        proxy_members: mProxy,
        resolution_kind: mResKind,
        notebook_id: notebookId,
      });
      setLiveAudit(res.audit);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '정족수 감사 실패');
    }
  };

  const resetMeetingForm = () => {
    setEditingMeetingId(null);
    setMType('당회');
    setMTitle('');
    setMDate(new Date().toISOString().slice(0, 10));
    setMLocation('당회실');
    setMChair('당회장');
    setMSec('서기');
    setMTotal(12);
    setMPresent(9);
    setMProxy(0);
    setMResKind('general');
    setMNotes('');
    setLiveAudit(null);
    setMAgenda([{ title: '', result: '가결', summary: '', resolution: '' }]);
  };

  const requestClose = () => {
    const isDirty = Boolean(
      editingMeetingId ||
        mTitle.trim() ||
        mNotes.trim() ||
        mAgenda.some((a) => a.title.trim() || a.summary.trim() || a.resolution.trim())
    );
    if (isDirty) {
      setConfirmAction({
        title: '작성 중인 회의록이 있습니다',
        description: '저장하지 않은 입력 내용이 사라집니다. 창을 닫으시겠습니까?',
        confirmLabel: '닫기',
        tone: 'warning',
        action: async () => {
          onClose();
        },
      });
      return;
    }
    onClose();
  };

  const startEditMeeting = (m: MeetingRecord) => {
    setEditingMeetingId(m.id);
    setMType(m.meeting_type || '당회');
    setMTitle(m.title || '');
    setMDate((m.meeting_date || '').slice(0, 10) || new Date().toISOString().slice(0, 10));
    setMLocation(m.location || '당회실');
    setMChair(m.chairperson || '당회장');
    setMSec(m.secretary || '서기');
    setMTotal(m.total_members || 0);
    setMPresent(m.present_members || 0);
    setMProxy(m.proxy_members || 0);
    setMResKind((m.resolution_kind as 'general' | 'officer_election' | 'bylaw_amendment') || 'general');
    setMAgenda(
      m.agenda && m.agenda.length > 0
        ? m.agenda.map((a) => ({ title: a.title || '', result: a.result || '가결', summary: a.summary || '', resolution: a.resolution || '' }))
        : [{ title: '', result: '가결', summary: '', resolution: '' }]
    );
    setMNotes(m.notes || '');
    bodyScrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleSaveMeeting = async () => {
    if (!mTitle.trim()) {
      setErr('회의 제목을 입력해 주세요.');
      return;
    }
    setSavingMeeting(true);
    try {
      const payload = {
        meeting_type: mType,
        title: mTitle.trim(),
        meeting_date: mDate,
        location: mLocation.trim(),
        chairperson: mChair.trim(),
        secretary: mSec.trim(),
        total_members: mTotal,
        present_members: mPresent,
        proxy_members: mProxy,
        resolution_kind: mResKind,
        agenda: mAgenda.filter((a) => a.title.trim()),
        notes: mNotes.trim(),
      };
      if (editingMeetingId) {
        await api.updateMeeting(editingMeetingId, payload);
        flash('회의록을 수정했습니다.');
      } else {
        await api.createMeeting(payload);
        flash('회의록을 저장했습니다.');
      }
      resetMeetingForm();
      await loadMeetings();
    } catch (e) {
      setErr(e instanceof Error ? e.message : '회의록 저장 실패');
    } finally {
      setSavingMeeting(false);
    }
  };

  const handlePublishMeeting = async (id: string) => {
    try {
      await api.publishMeetingToQa(id, notebookId);
      flash('결의록을 행정 Q&A 자료실에 등재했습니다.');
      await loadMeetings();
      onDocumentsUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : '결의록 등재 실패');
    }
  };

  const handleRunDiff = async () => {
    if (!oldDocId || !newDocId) return;
    setDiffLoading(true);
    setErr('');
    try {
      const res = await api.compareRegulations(oldDocId, newDocId);
      setDiffRes(res.diff);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '규정 비교 실패');
    } finally {
      setDiffLoading(false);
    }
  };

  const handleSaveProfile = async () => {
    setSavingProf(true);
    setErr('');
    try {
      const res = await api.saveChurchProfile({
        ...prof,
        departments: deptText.split(',').map((s) => s.trim()).filter(Boolean),
        approval_slots: slotsText.split(',').map((s) => s.trim()).filter(Boolean),
        discipleship_tracks: tracksText.split(',').map((s) => s.trim()).filter(Boolean),
        sync_default_notebook: true,
      });
      onProfileUpdated(res.profile);
      flash('교회 프로필을 저장하고 전체 시스템에 적용했습니다.');
    } catch (e) {
      setErr(e instanceof Error ? e.message : '프로필 저장 실패');
    } finally {
      setSavingProf(false);
    }
  };

  const handleRunOcrCleanAll = async () => {
    setOcrLoading(true);
    setErr('');
    try {
      const res = await api.cleanOcrAll(notebookId);
      setOcrReports(res.reports || []);
      flash(`스캔 PDF OCR 오타 자동 정제 완료: 총 ${res.total_fixes}건 교정`);
      onDocumentsUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'OCR 정제 중 오류 발생');
    } finally {
      setOcrLoading(false);
    }
  };

  return (
    <>
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      onClick={requestClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="행정 관리"
        onClick={(e) => e.stopPropagation()}
        className="modal-enter flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-lx-border bg-white shadow-2xl"
      >
        {/* Notion / Craft Modal Header */}
        <div className="flex items-start justify-between border-b border-lx-border bg-lx-surface px-6 pt-5 pb-0">
          <div>
            <h2 className="text-[18px] font-bold tracking-[-0.02em] text-lx-ink">
              행정 관리
            </h2>
            <div className="mt-3.5 flex gap-6">
              {(
                [
                  { id: 'meetings', label: '회의록' },
                  { id: 'resolutions', label: '결의록' },
                  { id: 'diff', label: '조문 비교' },
                  { id: 'profile', label: '교회 설정' },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setTab(t.id)}
                  className={`border-b-2 pb-2.5 text-[13.5px] font-semibold transition ${
                    tab === t.id
                      ? 'border-lx-ink text-lx-ink'
                      : 'border-transparent text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>
          <button
            type="button"
            onClick={requestClose}
            aria-label="닫기"
            className="rounded-md p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {(notice || err) && (
          <div className="border-b border-lx-border bg-lx-subtle px-6 py-2.5 text-[13px]">
            {notice && <div className="font-medium text-lx-ink">{notice}</div>}
            {err && <div className="font-medium text-lx-danger-ink">{err}</div>}
          </div>
        )}

        {/* Body */}
        <div ref={bodyScrollRef} className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
          {tab === 'meetings' && (
            <div className="space-y-8">
              <section className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-[15px] font-bold text-lx-ink">
                    {editingMeetingId ? '회의록 수정' : '새 회의록'}
                  </h3>
                  <button
                    type="button"
                    onClick={() => void handleRunQuorumAudit()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-black/[0.15] bg-white px-3 py-1.5 text-[13px] font-semibold text-lx-ink hover:bg-lx-hover"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    <span>정족수 규정 점검</span>
                  </button>
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  <select
                    value={mType}
                    onChange={(e) => setMType(e.target.value)}
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px] font-medium"
                  >
                    <option value="당회">당회</option>
                    <option value="제직회">제직회</option>
                    <option value="공동의회">공동의회</option>
                    <option value="부서회의">부서회의</option>
                  </select>
                  <input
                    type="text"
                    value={mTitle}
                    onChange={(e) => setMTitle(e.target.value)}
                    placeholder="회의 제목 (예: 2026년 12월 정기당회)"
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px] sm:col-span-2"
                  />
                  <input
                    type="date"
                    value={mDate}
                    onChange={(e) => setMDate(e.target.value)}
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px]"
                  />
                  <input
                    type="text"
                    value={mChair}
                    onChange={(e) => setMChair(e.target.value)}
                    placeholder="의장"
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px]"
                  />
                  <input
                    type="text"
                    value={mSec}
                    onChange={(e) => setMSec(e.target.value)}
                    placeholder="서기"
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px]"
                  />
                  <input
                    type="text"
                    value={mLocation}
                    onChange={(e) => setMLocation(e.target.value)}
                    placeholder="장소 (예: 당회실)"
                    className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px] sm:col-span-3"
                  />
                </div>

                <div className="grid gap-3 sm:grid-cols-4">
                  <label className="text-[12.5px] font-semibold text-lx-ink-2">
                    재적 인원
                    <input
                      type="number"
                      min={0}
                      value={mTotal}
                      onChange={(e) => setMTotal(Number(e.target.value) || 0)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] bg-white px-3 py-1.5 text-[13.5px]"
                    />
                  </label>
                  <label className="text-[12.5px] font-semibold text-lx-ink-2">
                    출석 인원
                    <input
                      type="number"
                      min={0}
                      value={mPresent}
                      onChange={(e) => setMPresent(Number(e.target.value) || 0)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] bg-white px-3 py-1.5 text-[13.5px]"
                    />
                  </label>
                  <label className="text-[12.5px] font-semibold text-lx-ink-2">
                    서면 위임
                    <input
                      type="number"
                      min={0}
                      value={mProxy}
                      onChange={(e) => setMProxy(Number(e.target.value) || 0)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] bg-white px-3 py-1.5 text-[13.5px]"
                    />
                  </label>
                  <label className="text-[12.5px] font-semibold text-lx-ink-2">
                    결의 성격
                    <select
                      value={mResKind}
                      onChange={(e) => setMResKind(e.target.value as 'general' | 'officer_election' | 'bylaw_amendment')}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] bg-white px-3 py-1.5 text-[13px]"
                    >
                      <option value="general">일반 결의 (과반수)</option>
                      <option value="officer_election">임직·청빙 (3분의 2)</option>
                      <option value="bylaw_amendment">정관 개정 (재적 과반수)</option>
                    </select>
                  </label>
                </div>

                {liveAudit && (
                  <div className="rounded-lg border border-lx-border bg-lx-subtle px-4 py-3.5 text-[13.5px]">
                    <div className="font-bold text-lx-ink">정족수 감사 결과: {liveAudit.status}</div>
                    <ul className="mt-2 space-y-1 text-lx-ink-2">
                      {liveAudit.checks.map((c, i) => (
                        <li key={i}>
                          [{c.status}] {c.item} — {c.detail}
                        </li>
                      ))}
                    </ul>
                    {liveAudit.citations?.length > 0 && (
                      <div className="mt-2 text-[12.5px] text-lx-muted">
                        참조 근거: {liveAudit.citations.map((ci) => `${ci.doc_title} p.${ci.page}`).join(' · ')}
                      </div>
                    )}
                  </div>
                )}

                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-bold text-lx-ink">안건 및 결의 주문</span>
                    <button
                      type="button"
                      onClick={() => setMAgenda((prev) => [...prev, { title: '', result: '가결', summary: '', resolution: '' }])}
                      className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-lx-ink-2 hover:text-lx-ink"
                    >
                      <Plus className="h-3.5 w-3.5" /> 안건 추가
                    </button>
                  </div>
                  {mAgenda.map((ag, idx) => (
                    <div key={idx} className="relative grid gap-2 rounded-lg border border-lx-border bg-lx-subtle p-3 sm:grid-cols-4">
                      {mAgenda.length > 1 && (
                        <button
                          type="button"
                          aria-label={`안건 ${idx + 1} 삭제`}
                          title="안건 삭제"
                          onClick={() => setMAgenda((prev) => prev.filter((_, i) => i !== idx))}
                          className="absolute right-1.5 top-1.5 rounded p-0.5 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <input
                        type="text"
                        placeholder={`안건 ${idx + 1} 제목`}
                        value={ag.title}
                        onChange={(e) =>
                          setMAgenda((prev) => prev.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)))
                        }
                        className="rounded-md border border-black/[0.12] bg-white px-3 py-1.5 pr-7 text-[13.5px] sm:col-span-3"
                      />
                      <select
                        value={ag.result}
                        onChange={(e) =>
                          setMAgenda((prev) => prev.map((x, i) => (i === idx ? { ...x, result: e.target.value } : x)))
                        }
                        className="rounded-md border border-black/[0.12] bg-white px-3 py-1.5 text-[13.5px] font-semibold"
                      >
                        <option value="가결">가결</option>
                        <option value="부결">부결</option>
                        <option value="보류">보류</option>
                      </select>
                      <input
                        type="text"
                        placeholder="안건 요약 · 토의 배경 (선택)"
                        value={ag.summary}
                        onChange={(e) =>
                          setMAgenda((prev) => prev.map((x, i) => (i === idx ? { ...x, summary: e.target.value } : x)))
                        }
                        className="rounded-md border border-black/[0.12] bg-white px-3 py-1.5 text-[13px] sm:col-span-4"
                      />
                      <input
                        type="text"
                        placeholder="결의 주문 (예: 원안대로 승인하기로 가결하다)"
                        value={ag.resolution}
                        onChange={(e) =>
                          setMAgenda((prev) => prev.map((x, i) => (i === idx ? { ...x, resolution: e.target.value } : x)))
                        }
                        className="rounded-md border border-black/[0.12] bg-white px-3 py-1.5 text-[13.5px] sm:col-span-4"
                      />
                    </div>
                  ))}
                </div>

                <div>
                  <label className="mb-1 block text-[12.5px] font-semibold text-lx-ink-2">회의 비고 · 후속 조치 메모</label>
                  <textarea
                    rows={2}
                    value={mNotes}
                    onChange={(e) => setMNotes(e.target.value)}
                    placeholder="차기 회의 확인 사항, 기도 제목, 공지 일정 등 (선택)"
                    className="w-full rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13px]"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={savingMeeting}
                    onClick={() => void handleSaveMeeting()}
                    className="inline-flex items-center gap-1.5 rounded-md bg-lx-ink px-4 py-2 text-[13.5px] font-semibold text-lx-surface hover:bg-lx-ink disabled:opacity-45"
                  >
                    {savingMeeting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    <span>{editingMeetingId ? '회의록 수정 저장' : '회의록 · 결의록 저장'}</span>
                  </button>
                  {editingMeetingId && (
                    <button
                      type="button"
                      onClick={resetMeetingForm}
                      className="rounded-md border border-black/[0.14] bg-white px-3.5 py-2 text-[13px] font-medium text-lx-ink-2"
                    >
                      편집 취소
                    </button>
                  )}
                </div>
              </section>

              <section className="border-t border-black/[0.08] pt-6">
                <h3 className="text-[15px] font-bold text-lx-ink">회의록 목록 ({meetings.length})</h3>
                {meetings.length === 0 ? (
                  <p className="mt-2 text-[13.5px] text-lx-muted">저장된 회의록이 아직 없습니다.</p>
                ) : (
                  <div className="mt-3 divide-y divide-black/[0.07] border-t border-b border-black/[0.07]">
                    {meetings.map((m) => (
                      <div key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-3.5">
                        <div>
                          <div className="text-[14.5px] font-bold text-lx-ink">
                            [{m.meeting_type}] {m.title}
                            {m.published_doc_id && (
                              <span className="ml-2 text-[12px] font-medium text-lx-accent">Q&amp;A 등재됨</span>
                            )}
                          </div>
                          <div className="mt-1 text-[13px] text-lx-muted">
                            {m.meeting_date} · 의장 {m.chairperson} · 출석 {m.present_members}/{m.total_members} ({m.quorum_audit?.status})
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => startEditMeeting(m)}
                            title="회의록 수정"
                            className="inline-flex items-center gap-1 rounded-md border border-black/[0.14] bg-white px-2.5 py-1.5 text-[12.5px] font-semibold text-lx-ink"
                          >
                            <Edit3 className="h-3.5 w-3.5" /> 수정
                          </button>
                          <button
                            type="button"
                            onClick={() => void api.downloadMeetingDocx(m.id, m.title)}
                            className="inline-flex items-center gap-1 rounded-md border border-black/[0.14] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-lx-ink"
                          >
                            <Download className="h-3.5 w-3.5" /> Word
                          </button>
                          <button
                            type="button"
                            disabled={!isAdmin}
                            title={isAdmin ? '행정 Q&A 자료실에 등재' : '관리자만 등재할 수 있습니다'}
                            onClick={() => void handlePublishMeeting(m.id)}
                            className="inline-flex items-center gap-1 rounded-md bg-lx-ink px-3 py-1.5 text-[12.5px] font-semibold text-lx-surface hover:bg-lx-ink disabled:opacity-40"
                          >
                            <Upload className="h-3.5 w-3.5" /> Q&amp;A 등재
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(m)}
                            aria-label="회의록 삭제"
                            className="rounded-md p-1.5 text-lx-muted hover:bg-black/[0.06] hover:text-lx-ink"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}

          {tab === 'resolutions' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="flex items-center gap-1.5 text-[15px] font-bold text-lx-ink">
                    <ScrollText className="h-4 w-4 text-lx-accent" />
                    <span>결의록 원장</span>
                  </h3>
                  <p className="mt-0.5 text-xs text-lx-muted">
                    당회·제직회·공동의회 결의의 발효일·일몰일·대체 관계를 추적합니다. (비공개 인사·징계 결의는 Q&amp;A 검색에서 자동 격리)
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void loadResolutions()}
                  className="chip-nowrap rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
                >
                  새로고침
                </button>
              </div>

              {resLoading ? (
                <div className="space-y-2.5 py-4" aria-label="결의록 원장 불러오는 중">
                  <LxSkeleton className="h-16 w-full rounded-xl" />
                  <LxSkeleton className="h-16 w-full rounded-xl" />
                </div>
              ) : resolutions.length === 0 ? (
                <LxEmptyState
                  icon={ScrollText}
                  title="등재된 결의록 원장 항목이 없습니다"
                  hint="회의록 저장 후 [Q&A 등재]를 실행하면 자동 색인됩니다."
                />
              ) : (
                <div className="space-y-2.5">
                  {resolutions.map((r) => (
                    <div key={r.id} className="rounded-xl border border-lx-border bg-lx-surface p-3.5 space-y-2">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-semibold ${
                                r.status === 'active'
                                  ? 'bg-lx-positive-bg text-lx-positive-ink'
                                  : r.status === 'superseded'
                                    ? 'bg-lx-danger-bg text-lx-danger-ink'
                                    : 'bg-lx-warn-bg text-lx-warn-ink'
                              }`}
                            >
                              {r.status === 'active' ? '현행 유효' : r.status === 'superseded' ? '후속 결의로 대체됨' : '기한 만료'}
                            </span>
                            <span
                              className={`chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-medium ${
                                r.visibility === 'admin_only'
                                  ? 'bg-lx-warn-bg text-lx-warn-ink'
                                  : 'bg-lx-accent-soft text-lx-accent'
                              }`}
                            >
                              {r.visibility === 'admin_only' ? '관리자 전용(Q&A 비공개)' : '전체 공개'}
                            </span>
                            <span className="font-mono text-[11.5px] text-lx-muted">{r.meeting_date}</span>
                          </div>
                          <h4 className="mt-1 text-sm font-bold text-lx-ink">{r.title}</h4>
                          {r.summary && <p className="mt-1 text-xs leading-relaxed text-lx-ink-2">{r.summary}</p>}
                          {(r.effective_from || r.sunset_date) && (
                            <p className="mt-1 font-mono text-[11.5px] text-lx-muted">
                              {r.effective_from ? `발효 ${r.effective_from}` : ''}
                              {r.sunset_date ? ` · 일몰 ${r.sunset_date}` : ''}
                            </p>
                          )}
                        </div>
                      </div>
                      {isAdmin && r.status === 'active' && resolutions.length > 1 && (
                        <div className="flex flex-wrap items-center gap-2 border-t border-lx-border pt-2">
                          <select
                            aria-label="대체할 후속 결의 선택"
                            value={supersedeMap[r.id] || ''}
                            onChange={(e) => setSupersedeMap((prev) => ({ ...prev, [r.id]: e.target.value }))}
                            className="min-w-0 flex-1 rounded-md border border-lx-border bg-lx-rail px-2.5 py-1 text-xs text-lx-ink"
                          >
                            <option value="">후속 결의로 대체 연결...</option>
                            {resolutions
                              .filter((other) => other.id !== r.id)
                              .map((other) => (
                                <option key={other.id} value={other.id}>
                                  [{other.meeting_date}] {other.title}
                                </option>
                              ))}
                          </select>
                          <button
                            type="button"
                            disabled={!supersedeMap[r.id]}
                            onClick={() => {
                              const target = supersedeMap[r.id];
                              if (!target) return;
                              setConfirmAction({
                                title: '후속 결의 대체 연결',
                                description: `"${r.title}" 결의를 선택한 후속 결의로 대체(효력 승계) 처리하시겠습니까?`,
                                confirmLabel: '대체 연결',
                                tone: 'warning',
                                action: async () => {
                                  try {
                                    await api.supersedeResolution(r.id, target);
                                    flash('선행 결의를 후속 결의로 대체 연결했습니다.');
                                    await loadResolutions();
                                  } catch (e) {
                                    setErr(e instanceof Error ? e.message : '대체 연결에 실패했습니다.');
                                  }
                                },
                              });
                            }}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-xs font-semibold text-lx-accent-ink disabled:opacity-45"
                          >
                            <Link2 className="h-3 w-3" />
                            <span>대체 연결</span>
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === 'diff' && (
            <div className="space-y-5">
              <div className="grid gap-3 sm:grid-cols-5">
                <select
                  value={oldDocId}
                  onChange={(e) => setOldDocId(e.target.value)}
                  className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px] sm:col-span-2"
                >
                  {documents.map((d) => (
                    <option key={d.id} value={d.id}>
                      기준(구): {d.title}
                    </option>
                  ))}
                </select>
                <select
                  value={newDocId}
                  onChange={(e) => setNewDocId(e.target.value)}
                  className="rounded-lg border border-black/[0.14] bg-white px-3 py-2 text-[13.5px] sm:col-span-2"
                >
                  {documents.map((d) => (
                    <option key={d.id} value={d.id}>
                      비교(신): {d.title}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={diffLoading || !oldDocId || !newDocId}
                  onClick={() => void handleRunDiff()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-md bg-lx-ink px-3 py-2 text-[13px] font-semibold text-lx-surface hover:bg-lx-ink disabled:opacity-45"
                >
                  {diffLoading && <span className="h-2 w-2 rounded-full bg-current opacity-75" />}
                  <span>조문 비교</span>
                </button>
              </div>

              {diffRes && (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-4 border-b border-black/[0.08] pb-3 text-[13.5px] font-semibold text-lx-ink">
                    <span>신설 {diffRes.summary.added}건</span>
                    <span>개정 {diffRes.summary.modified}건</span>
                    <span>삭제 {diffRes.summary.removed}건</span>
                    <span className="text-lx-muted">유지 {diffRes.summary.unchanged}건</span>
                  </div>
                  <div className="overflow-x-auto rounded-lg border border-lx-border">
                    <table className="w-full border-collapse text-[13.5px]">
                      <thead>
                        <tr className="border-b border-lx-border bg-lx-subtle text-left">
                          <th className="p-3 font-bold">조항 · 구분</th>
                          <th className="p-3 font-bold">현행 ({diffRes.old_doc.title})</th>
                          <th className="p-3 font-bold">개정 ({diffRes.new_doc.title})</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-black/[0.07]">
                        {diffRes.rows.map((r, i) => {
                          const { beforeTokens, afterTokens } = diffTokensLcs(r.before || '', r.after || '');
                          return (
                            <tr key={i} className="align-top">
                              <td className="w-44 p-3 font-semibold text-lx-ink">
                                <div className="text-[12px] text-lx-muted">{r.status}</div>
                                <div className="mt-0.5">{r.article}</div>
                              </td>
                              <td className="p-3 leading-[1.7] text-lx-muted whitespace-pre-wrap">
                                {beforeTokens.map((tok, ti) =>
                                  tok.kind === 'delete' ? (
                                    <del key={ti} className="rounded bg-lx-danger-bg px-0.5 text-lx-danger-ink line-through">
                                      {tok.text}
                                    </del>
                                  ) : (
                                    <React.Fragment key={ti}>{tok.text}</React.Fragment>
                                  )
                                )}
                              </td>
                              <td className="p-3 leading-[1.7] text-lx-ink whitespace-pre-wrap">
                                {afterTokens.map((tok, ti) =>
                                  tok.kind === 'insert' ? (
                                    <ins key={ti} className="rounded bg-lx-positive-bg px-0.5 font-medium text-lx-positive-ink no-underline">
                                      {tok.text}
                                    </ins>
                                  ) : (
                                    <React.Fragment key={ti}>{tok.text}</React.Fragment>
                                  )
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === 'profile' && (
            <div className="space-y-8">
              {/* OCR Auto-Cleaner */}
              <section className="flex flex-wrap items-center justify-between gap-4 border-b border-black/[0.08] pb-6">
                <div className="max-w-xl">
                  <h3 className="text-[15.5px] font-bold text-lx-ink">OCR 오타 정제</h3>
                  <p className="mt-1 text-[13.5px] leading-[1.7] text-lx-ink-2">
                    옛 스캔본의 깨진 조항 번호와 한자·자모 오타를 일괄 교정하고 검색 색인을 자동으로 갱신합니다.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={!isAdmin || ocrLoading}
                  onClick={() => void handleRunOcrCleanAll()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-black/[0.15] bg-white px-4 py-2 text-[13px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
                >
                  {ocrLoading && <span className="h-2 w-2 rounded-full bg-current opacity-75" />}
                  <span>전체 문서 OCR 정제 실행</span>
                </button>
                {ocrReports.length > 0 && (
                  <div className="w-full divide-y divide-black/[0.06] rounded-lg border border-black/[0.08] bg-lx-surface px-4 py-2 text-[13px]">
                    {ocrReports.map((rep) => (
                      <div key={rep.doc_id} className="flex justify-between py-1.5">
                        <span className="font-semibold text-lx-ink">{rep.doc_title}</span>
                        <span className="text-lx-ink-2">
                          {rep.total_fixes}건 교정 (페이지 {rep.pages_fixed} / 청크 {rep.chunks_fixed})
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Church Profile Whitelabel */}
              <section className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-[15.5px] font-bold text-lx-ink">교회 프로필</h3>
                    <p className="mt-0.5 text-[13px] text-lx-muted">
                      교회명·교단·부서·결재선·양육 과정을 코드 수정 없이 변경하고 JSON으로 내보낼 수 있습니다.
                    </p>
                  </div>
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={() =>
                        setConfirmAction({
                          title: '교회 프로필 기본값 복원',
                          description: '입력된 교회명·부서·결재선·양육 과정 설정을 기본값으로 되돌리시겠습니까?',
                          confirmLabel: '복원',
                          tone: 'warning',
                          action: async () => {
                            try {
                              const res = await api.resetChurchProfile();
                              onProfileUpdated(res.profile);
                              flash('기본 교회 프로필로 복원했습니다.');
                            } catch (e) {
                              setErr(e instanceof Error ? e.message : '기본값 복원에 실패했습니다.');
                            }
                          },
                        })
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-black/[0.14] px-3 py-1.5 text-[12.5px] font-medium text-lx-ink-2"
                    >
                      <RotateCcw className="h-3.5 w-3.5" /> 기본값 복원
                    </button>
                  )}
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="text-[13px] font-semibold text-lx-ink-2">
                    교회명
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={prof.church_name}
                      onChange={(e) => setProf((p) => ({ ...p, church_name: e.target.value }))}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2">
                    프로그램 상단 제목
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={prof.app_title}
                      onChange={(e) => setProf((p) => ({ ...p, app_title: e.target.value }))}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2 sm:col-span-2">
                    프로그램 소개 · 설명
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={prof.tagline}
                      onChange={(e) => setProf((p) => ({ ...p, tagline: e.target.value }))}
                      placeholder="말씀·텍스트(Lexis) + 공간(-ia) — 문서와 책에서 지혜를 길어 올리는 지능형 작업실"
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2">
                    소속 교단
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={prof.denomination}
                      onChange={(e) => setProf((p) => ({ ...p, denomination: e.target.value }))}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2">
                    대표 결재선 (쉼표 구분)
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={slotsText}
                      onChange={(e) => setSlotsText(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2 sm:col-span-2">
                    교회 부서 목록 (쉼표 구분)
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={deptText}
                      onChange={(e) => setDeptText(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                  <label className="text-[13px] font-semibold text-lx-ink-2 sm:col-span-2">
                    대표 양육 · 제자훈련 과정 (쉼표 구분)
                    <input
                      type="text"
                      disabled={!isAdmin}
                      value={tracksText}
                      onChange={(e) => setTracksText(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-black/[0.14] px-3 py-2 text-[14px]"
                    />
                  </label>
                </div>

                {isAdmin && (
                  <div className="flex flex-wrap items-center gap-2.5 pt-2">
                    <button
                      type="button"
                      disabled={savingProf}
                      onClick={() => void handleSaveProfile()}
                      className="inline-flex items-center gap-1.5 rounded-md bg-lx-ink px-4 py-2 text-[13.5px] font-semibold text-lx-surface hover:bg-lx-ink disabled:opacity-45"
                    >
                      {savingProf ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                      <span>프로필 저장</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void triggerTicketDownload('/api/profile/export', 'church_profile.json')}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-black/[0.15] px-4 py-2 text-[13px] font-semibold text-lx-ink hover:bg-lx-hover"
                    >
                      <Download className="h-3.5 w-3.5" /> 보급용 JSON 내보내기
                    </button>
                  </div>
                )}
              </section>
            </div>
          )}
        </div>
      </div>
    </div>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="회의록 삭제"
        description={`"${deleteTarget?.title || ''}" 회의록을 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onConfirm={async () => {
          if (!deleteTarget) return;
          const id = deleteTarget.id;
          setDeleteTarget(null);
          try {
            await api.deleteMeeting(id);
            await loadMeetings();
          } catch (e) {
            setErr(e instanceof Error ? e.message : '회의록 삭제에 실패했습니다.');
          }
        }}
        onCancel={() => setDeleteTarget(null)}
      />

      <ConfirmModal
        open={Boolean(confirmAction)}
        title={confirmAction?.title || ''}
        description={confirmAction?.description || ''}
        confirmLabel={confirmAction?.confirmLabel || '확인'}
        tone={confirmAction?.tone || 'warning'}
        onCancel={() => setConfirmAction(null)}
        onConfirm={async () => {
          const fn = confirmAction?.action;
          setConfirmAction(null);
          if (fn) await fn();
        }}
      />
    </>
  );
};
