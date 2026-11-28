import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Phone } from 'lucide-react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';

const isReservationActive = (r) =>
  r.status === 'pending_centre' ||
  r.status === 'reserved' ||
  (r.status === 'partially_issued' && Number(r.units_reserved || 0) > 0);

const isReservationIssuedHistory = (r) =>
  r.status === 'issued' ||
  (r.status === 'partially_issued' && Number(r.units_reserved || 0) === 0 && Number(r.units_issued || 0) > 0);

export default function CentreReservations() {
  const [rows, setRows] = useState([]);
  const [sectionTab, setSectionTab] = useState('active'); // 'active' | 'history' | 'closed'
  const [activeFilter, setActiveFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [unitsMap, setUnitsMap] = useState({});
  const [issueUnitsMap, setIssueUnitsMap] = useState({});
  const [busyId, setBusyId] = useState(null);
  const [issueConfirmId, setIssueConfirmId] = useState(null);
  const [issueNotes, setIssueNotes] = useState('');

  const load = () => {
    setLoading(true);
    bloodCentreService
      .getReservations()
      .then((res) => setRows(res.data || []))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load reservations.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const getUnits = (r) => Number(unitsMap[r.id] || Math.max(1, r.units_requested - r.units_issued - r.units_reserved));
  const getIssueUnits = (r) => {
    const val = Number(issueUnitsMap[r.id] ?? r.units_reserved ?? 1);
    return Math.min(Math.max(1, val), Number(r.units_reserved || 1));
  };

  const act = async (reservationId, fn, successText) => {
    if (busyId === reservationId) return;
    setError('');
    setMsg('');
    setBusyId(reservationId);
    try {
      await fn();
      if (successText) setMsg(successText);
      setIssueConfirmId(null);
      setIssueNotes('');
      load();
    } catch (err) {
      setError(err.response?.data?.detail || 'Operation failed.');
    } finally {
      setBusyId(null);
    }
  };

  const activeRows = rows.filter(isReservationActive);
  const historyRows = rows.filter(isReservationIssuedHistory);
  const closedRows = rows.filter((r) => !isReservationActive(r) && !isReservationIssuedHistory(r));

  const displayedRows =
    sectionTab === 'active'
      ? activeRows.filter((r) => {
          if (activeFilter === 'all') return true;
          if (activeFilter === 'accepted') return r.status === 'pending_centre' && r.is_confirmed;
          return r.status === activeFilter;
        })
      : sectionTab === 'history'
      ? historyRows
      : closedRows;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Stock Reservations &amp; Issuance</h1>
        <p className="text-sm text-surface-500">
          Active reservations hold pending, accepted, reserved, and partial-issue items with remaining units. Fully issued records move to Issued / Completed History.
        </p>
      </div>
      {error && <Alert type="error" message={error} />}
      {msg && <Alert type="success" message={msg} />}

      {/* Top-level Lifecycle Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-surface-200 pb-3">
        {[
          { key: 'active', label: `Active Reservations (${activeRows.length})` },
          { key: 'history', label: `Issued / Completed History (${historyRows.length})` },
          { key: 'closed', label: `Declined / Cancelled / Expired (${closedRows.length})` },
        ].map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => {
              setSectionTab(tab.key);
              setActiveFilter('all');
            }}
            className={`px-4 py-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              sectionTab === tab.key
                ? 'bg-primary-600 text-white'
                : 'bg-surface-100 text-surface-700 hover:bg-surface-200'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {sectionTab === 'active' && (
        <div className="flex flex-wrap gap-2">
          {[
            { key: 'all', label: 'All Active' },
            { key: 'pending_centre', label: 'Pending Confirmation' },
            { key: 'accepted', label: 'Accepted by Centre' },
            { key: 'reserved', label: 'Reserved' },
            { key: 'partially_issued', label: 'Partially Issued' },
          ].map((sub) => (
            <button
              key={sub.key}
              type="button"
              onClick={() => setActiveFilter(sub.key)}
              className={`px-3 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                activeFilter === sub.key
                  ? 'bg-surface-900 text-white'
                  : 'bg-white border border-surface-200 text-surface-600 hover:bg-surface-50'
              }`}
            >
              {sub.label}
            </button>
          ))}
        </div>
      )}

      {loading ? <div className="flex justify-center py-8"><Spinner /></div> : (
        <div className="space-y-3">
          {displayedRows.length === 0 ? (
            <Card className="p-6 text-sm text-surface-500">
              {sectionTab === 'active'
                ? 'No active reservations requiring action.'
                : sectionTab === 'history'
                ? 'No fully issued reservations in history yet.'
                : 'No declined, cancelled, or expired reservations.'}
            </Card>
          ) : displayedRows.map((r) => (
            <Card key={r.id} className="p-5 flex flex-col sm:flex-row sm:items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-surface-900">
                    Reservation #{r.id} • Request #{r.request_id} • {r.blood_group} ({r.component.toUpperCase()})
                  </span>
                  <Badge color={
                    r.status === 'issued' ? 'success' :
                    r.status === 'reserved' ? 'info' :
                    r.status === 'partially_issued' ? 'warning' :
                    r.status === 'pending_centre' ? 'warning' : 'error'
                  }>
                    {r.status.replace(/_/g, ' ').toUpperCase()}
                  </Badge>
                  {r.is_confirmed && r.status === 'pending_centre' && (
                    <Badge color="success">Accepted by Centre</Badge>
                  )}
                  {r.urgency && (
                    <Badge color={r.urgency === 'critical' ? 'error' : r.urgency === 'urgent' ? 'warning' : 'info'}>
                      {String(r.urgency).toUpperCase()}
                    </Badge>
                  )}
                </div>

                <p className="text-xs text-surface-600 mt-1">
                  Required: {r.units_requested} unit(s) • Reserved Remaining: {r.units_reserved} • Issued: {r.units_issued} • Reserved On: {r.created_at ? new Date(r.created_at).toLocaleString() : 'N/A'}
                </p>

                {sectionTab === 'history' && (
                  <p className="text-xs text-emerald-700 font-medium mt-1">
                    Issued On: {r.issued_at ? new Date(r.issued_at).toLocaleString() : 'N/A'}
                    {r.issued_by_name ? ` • Issued By: ${r.issued_by_name}` : ''}
                  </p>
                )}

                <div className="mt-2.5 p-3 rounded-lg bg-surface-50 border border-surface-200 text-xs text-surface-700 grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div className="space-y-1">
                    <p className="font-semibold text-surface-900 uppercase tracking-wider text-[11px]">Requester Details</p>
                    <p><span className="font-semibold">Full Name:</span> {r.requester_name || 'N/A'}</p>
                    <p className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-semibold">Requester Phone:</span>{' '}
                      {r.requester_phone ? (
                        <a href={`tel:${r.requester_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                          <Phone className="w-3 h-3" /> {r.requester_phone}
                        </a>
                      ) : (
                        <span className="text-surface-500">Not recorded on profile</span>
                      )}
                    </p>
                  </div>
                  <div className="space-y-1">
                    <p className="font-semibold text-surface-900 uppercase tracking-wider text-[11px]">Patient &amp; Required Blood Location</p>
                    <p><span className="font-semibold">Patient Name:</span> {r.patient_name || 'N/A'}</p>
                    <p className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-semibold">Patient Contact:</span>{' '}
                      {r.patient_contact_phone ? (
                        <a href={`tel:${r.patient_contact_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                          <Phone className="w-3 h-3" /> {r.patient_contact_phone}
                        </a>
                      ) : (
                        <span className="text-surface-500">Not recorded</span>
                      )}
                    </p>
                    <p>
                      <span className="font-semibold">Patient&apos;s Required Blood Location:</span>{' '}
                      {[r.hospital_name, r.hospital_address, r.request_city].filter(Boolean).join(', ') || 'Not recorded'}
                    </p>
                  </div>
                </div>
              </div>

              {sectionTab === 'active' && (
                <div className="flex flex-col items-end gap-2 shrink-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Link to={`/blood-centre/requests/${r.request_id}`}>
                      <Button size="sm" variant="outline">View Details</Button>
                    </Link>
                    {r.status === 'pending_centre' && (
                      <>
                        <input
                          type="number"
                          min="1"
                          max={r.units_requested}
                          value={getUnits(r)}
                          disabled={busyId === r.id}
                          onChange={(e) => setUnitsMap({ ...unitsMap, [r.id]: e.target.value })}
                          className="w-16 border border-surface-300 rounded-lg px-2 py-1 text-sm"
                        />
                        <Button
                          size="sm"
                          disabled={busyId === r.id}
                          onClick={() => act(r.id, () => bloodCentreService.reserveStock(r.id, { units: getUnits(r) }), `Reserved ${getUnits(r)} unit(s) for Reservation #${r.id}.`)}
                        >
                          {busyId === r.id ? 'Reserving...' : 'Reserve Blood'}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === r.id}
                          onClick={() => act(r.id, () => bloodCentreService.declineReservation(r.id, { reason: 'Insufficient local capacity' }), `Reservation #${r.id} declined.`)}
                        >
                          Decline
                        </Button>
                      </>
                    )}
                    {(r.status === 'reserved' || r.status === 'partially_issued') && r.units_reserved > 0 && issueConfirmId !== r.id && (
                      <Button
                        size="sm"
                        disabled={busyId === r.id}
                        onClick={() => {
                          setIssueConfirmId(r.id);
                          setIssueUnitsMap({ ...issueUnitsMap, [r.id]: r.units_reserved });
                          setIssueNotes('');
                        }}
                      >
                        Issue Blood ({r.units_reserved})
                      </Button>
                    )}
                  </div>
                  {(r.status === 'reserved' || r.status === 'partially_issued') && r.units_reserved > 0 && issueConfirmId === r.id && (
                    <div className="p-3 rounded-lg border border-amber-200 bg-amber-50 text-xs space-y-2 w-full sm:w-80">
                      <p className="font-semibold text-surface-900">
                        Confirm physical blood issue for {r.patient_name || `Request #${r.request_id}`} (max {r.units_reserved} unit(s)):
                      </p>
                      <div className="flex items-center gap-2">
                        <label className="text-xs font-medium text-surface-700 shrink-0">Units to Issue:</label>
                        <input
                          type="number"
                          min={1}
                          max={r.units_reserved}
                          value={getIssueUnits(r)}
                          disabled={busyId === r.id}
                          onChange={(e) => setIssueUnitsMap({ ...issueUnitsMap, [r.id]: e.target.value })}
                          className="w-20 border border-surface-300 rounded-lg px-2 py-1 text-xs bg-white"
                        />
                      </div>
                      <input
                        type="text"
                        value={issueNotes}
                        onChange={(e) => setIssueNotes(e.target.value)}
                        placeholder="Issue reference / staff note (optional)"
                        className="w-full border border-surface-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                      />
                      <div className="flex items-center gap-2">
                        <Button
                          size="sm"
                          disabled={busyId === r.id}
                          onClick={() => {
                            const qty = getIssueUnits(r);
                            return act(
                              r.id,
                              () => bloodCentreService.issueStock(r.id, { units: qty, notes: issueNotes.trim() || null }),
                              `Issued ${qty} unit(s) for Reservation #${r.id}.`
                            );
                          }}
                        >
                          {busyId === r.id ? 'Issuing...' : 'Confirm Issue Blood'}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === r.id}
                          onClick={() => setIssueConfirmId(null)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
