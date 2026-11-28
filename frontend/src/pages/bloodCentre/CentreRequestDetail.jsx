import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Phone, MapPin, Droplets, AlertCircle, CheckCircle2, XCircle } from 'lucide-react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';

export default function CentreRequestDetail() {
  const { id } = useParams();
  const [reqData, setReqData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [showReject, setShowReject] = useState(false);
  const [rejectReason, setRejectReason] = useState('');

  const loadDetail = () => {
    setLoading(true);
    setError('');
    bloodCentreService
      .getRequestDetail(id)
      .then((res) => setReqData(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load request details.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const handleAccept = async () => {
    if (busy) return;
    setBusy(true);
    setError('');
    setMsg('');
    try {
      await bloodCentreService.confirmRequest(id);
      setMsg('Request accepted by your blood centre. Stock has NOT been reserved yet — go to Active Reservations to explicitly reserve blood.');
      loadDetail();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to accept request.');
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async (e) => {
    e.preventDefault();
    if (busy || !rejectReason.trim()) return;
    setBusy(true);
    setError('');
    setMsg('');
    try {
      await bloodCentreService.rejectRequest(id, { reason: rejectReason.trim() });
      setMsg('Request rejected and requester notified with your reason.');
      setShowReject(false);
      setRejectReason('');
      loadDetail();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to reject request.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error && !reqData) {
    return (
      <div className="space-y-4">
        <Link to="/blood-centre/requests" className="inline-flex items-center gap-1.5 text-sm text-primary-600 hover:underline">
          <ArrowLeft className="w-4 h-4" /> Back to Incoming Requests
        </Link>
        <Alert type="error" message={error} />
      </div>
    );
  }
  if (!reqData) return null;

  const rsv = reqData.reservation;
  const isAccepted = Boolean(rsv?.is_confirmed && rsv?.status !== 'declined');
  const isRejected = rsv?.status === 'declined';
  const hasStockAction = rsv && ['reserved', 'partially_issued', 'issued'].includes(rsv.status);
  const canAcceptOrReject = !hasStockAction && !isRejected && !['cancelled', 'expired', 'fulfilled'].includes(reqData.status);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <Link to="/blood-centre/requests" className="inline-flex items-center gap-1.5 text-sm font-medium text-primary-600 hover:underline">
          <ArrowLeft className="w-4 h-4" /> Back to Incoming Requests
        </Link>
        <div className="flex items-center gap-2">
          <Badge color={reqData.urgency === 'critical' ? 'error' : reqData.urgency === 'urgent' ? 'warning' : 'info'}>
            {String(reqData.urgency).toUpperCase()}
          </Badge>
          <Badge color="surface">{String(reqData.status).replace(/_/g, ' ').toUpperCase()}</Badge>
          {isAccepted && <Badge color="success">Accepted by Centre</Badge>}
          {isRejected && <Badge color="error">Rejected by Centre</Badge>}
        </div>
      </div>

      {msg && <Alert type="success" message={msg} />}
      {error && <Alert type="error" message={error} />}

      <Card className="p-6 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-surface-100 pb-4">
          <div>
            <h1 className="text-2xl font-bold text-surface-900">
              Request #{reqData.id} • {reqData.blood_group} ({String(reqData.component || 'whole_blood').toUpperCase()})
            </h1>
            <p className="text-sm text-surface-500 mt-1">
              Required Units: <span className="font-semibold text-surface-900">{reqData.units_needed}</span> • Required Date: {reqData.required_date}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-primary-50 border border-primary-200 text-right">
            <p className="text-xs font-semibold text-primary-700 uppercase tracking-wider">Your Usable Stock</p>
            <p className="text-xl font-bold text-primary-900 flex items-center justify-end gap-1.5 mt-0.5">
              <Droplets className="w-4 h-4 text-primary-600" />
              {reqData.centre_usable_stock} unit(s)
            </p>
            <p className="text-[11px] text-primary-700">({reqData.centre_exact_stock} exact {reqData.blood_group})</p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
          <div className="p-4 rounded-xl bg-surface-50 border border-surface-200 space-y-1.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-surface-500">Patient &amp; Required Blood Location</p>
            <p><span className="font-semibold text-surface-900">Patient Name:</span> {reqData.patient_name}</p>
            <p className="flex items-center gap-1.5">
              <span className="font-semibold text-surface-900">Patient Contact:</span>
              {reqData.patient_contact_phone ? (
                <a href={`tel:${reqData.patient_contact_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                  <Phone className="w-3.5 h-3.5" /> {reqData.patient_contact_phone}
                </a>
              ) : 'Not recorded'}
            </p>
            <p className="flex items-start gap-1.5">
              <MapPin className="w-4 h-4 text-surface-400 shrink-0 mt-0.5" />
              <span>
                <span className="font-semibold text-surface-900">Location:</span>{' '}
                {[reqData.hospital_name, reqData.hospital_address, reqData.city].filter(Boolean).join(', ')}
              </span>
            </p>
          </div>

          <div className="p-4 rounded-xl bg-surface-50 border border-surface-200 space-y-1.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-surface-500">Requester Details</p>
            <p><span className="font-semibold text-surface-900">Requester Name:</span> {reqData.requester_name || 'N/A'}</p>
            <p className="flex items-center gap-1.5">
              <span className="font-semibold text-surface-900">Requester Phone:</span>
              {reqData.requester_phone ? (
                <a href={`tel:${reqData.requester_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                  <Phone className="w-3.5 h-3.5" /> {reqData.requester_phone}
                </a>
              ) : 'Not recorded on profile'}
            </p>
            <p><span className="font-semibold text-surface-900">Routing Mode:</span> {String(reqData.routing_mode || 'blood_centre_first').replace(/_/g, ' ').toUpperCase()}</p>
          </div>
        </div>

        {reqData.description && (
          <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-sm">
            <p className="text-xs font-semibold uppercase tracking-wider text-amber-800 mb-1 flex items-center gap-1.5">
              <AlertCircle className="w-3.5 h-3.5" /> Clinical / Hospital Notes
            </p>
            <p className="text-surface-800">{reqData.description}</p>
          </div>
        )}

        {rsv?.notes && (
          <div className="p-4 rounded-xl bg-surface-50 border border-surface-200 text-xs text-surface-700 whitespace-pre-line">
            <p className="font-semibold text-surface-900 mb-1">Centre Audit History</p>
            {rsv.notes}
          </div>
        )}

        <div className="pt-2 border-t border-surface-100 flex flex-wrap items-center gap-3">
          {canAcceptOrReject && !isAccepted && (
            <Button onClick={handleAccept} disabled={busy}>
              <CheckCircle2 className="w-4 h-4 mr-1.5" />
              {busy ? 'Processing...' : 'Accept Request'}
            </Button>
          )}
          {canAcceptOrReject && !showReject && (
            <Button variant="outline" onClick={() => setShowReject(true)} disabled={busy}>
              <XCircle className="w-4 h-4 mr-1.5" />
              Reject Request
            </Button>
          )}
          {(isAccepted || hasStockAction) && (
            <Link to="/blood-centre/reservations">
              <Button variant="outline">Go to Active Reservations (Reserve / Issue Blood)</Button>
            </Link>
          )}
        </div>

        {showReject && (
          <form onSubmit={handleReject} className="p-4 rounded-xl border border-red-200 bg-red-50 space-y-3">
            <label className="block text-xs font-semibold text-red-900">
              Rejection Reason * (sent to requester and recorded in audit history)
            </label>
            <textarea
              rows={2}
              required
              minLength={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g., Specific blood component currently out of stock"
              className="w-full border border-red-300 rounded-lg px-3 py-2 text-sm bg-white"
            />
            <div className="flex items-center gap-2">
              <Button type="submit" size="sm" disabled={busy || rejectReason.trim().length < 3}>
                {busy ? 'Rejecting...' : 'Confirm Reject Request'}
              </Button>
              <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setShowReject(false)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </Card>
    </div>
  );
}
