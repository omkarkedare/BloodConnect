import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { FileText, MapPin, Calendar, Activity, Check, X, Users, AlertCircle, Clock, CheckCircle2, Droplet, Phone, Mail, ShieldCheck } from 'lucide-react';
import requestService from '../../services/requestService';
import responseService from '../../services/responseService';
import Card from '../../components/ui/Card';
import Badge from '../../components/ui/Badge';
import StatusBadge from '../../components/ui/StatusBadge';
import Spinner from '../../components/ui/Spinner';
import Alert from '../../components/ui/Alert';
import EmptyState from '../../components/ui/EmptyState';
import Button from '../../components/ui/Button';

export default function RequesterRequestDetail() {
  const { id } = useParams();
  const [request, setRequest] = useState(null);
  const [matches, setMatches] = useState([]);
  const [responses, setResponses] = useState([]);
  const [matchingCentres, setMatchingCentres] = useState([]);
  const [reservations, setReservations] = useState([]);
  const [selectedCentre, setSelectedCentre] = useState(null);
  const [reserveUnits, setReserveUnits] = useState(1);
  const [reserveNotes, setReserveNotes] = useState('');
  const [reserving, setReserving] = useState(false);
  const [actionAlert, setActionAlert] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetchData();
  }, [id]);

  const fetchData = async () => {
    try {
      setLoading(true);
      setError(null);
      
      const reqRes = await requestService.getRequest(id);
      setRequest(reqRes.data);
      setReserveUnits(reqRes.data?.units_needed || 1);

      const [matchRes, centresRes, resvRes, respRes] = await Promise.all([
        requestService.getMatches(id).catch(() => ({ data: [] })),
        requestService.getMatchingCentres(id).catch(() => ({ data: [] })),
        requestService.getReservations(id).catch(() => ({ data: [] })),
        requestService.getResponses(id).catch(() => ({ data: [] }))
      ]);

      setMatches(matchRes.data);
      setMatchingCentres(centresRes.data || []);
      setReservations(resvRes.data || []);
      setResponses(respRes.data);
    } catch (err) {
      setError('Failed to fetch request details.');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmCentreReservation = async (e) => {
    e.preventDefault();
    if (!selectedCentre) return;
    setReserving(true);
    setActionAlert(null);
    try {
      await requestService.selectCentre(id, {
        centre_id: selectedCentre.centre_id,
        units: Number(reserveUnits) || 1,
        notes: reserveNotes.trim() || null,
      });
      setActionAlert({
        type: 'success',
        message: `Reservation request sent to ${selectedCentre.centre_name}. The blood centre will review and confirm stock.`,
      });
      setSelectedCentre(null);
      setReserveNotes('');
      fetchData();
    } catch (err) {
      setActionAlert({
        type: 'error',
        message: err.response?.data?.detail || 'Failed to submit centre reservation.',
      });
    } finally {
      setReserving(false);
    }
  };

  const handleResponseAction = async (responseId, status) => {
    try {
      await responseService.updateResponse(responseId, { status });
      fetchData(); // Refresh data
    } catch (err) {
      alert('Failed to update response.');
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error || !request) return <Alert type="error" message={error || 'Request not found'} />;

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold text-surface-900">Request Details</h1>
          <p className="text-surface-500 mt-1">Review request info, matches, and donation progress</p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <StatusBadge status={(request.display_status || request.status).toLowerCase()} />
          {request.required_units > 1 && (request.display_status === 'PARTIALLY_VERIFIED' || request.display_status === 'VERIFIED') && (
            <span className="text-xs font-medium text-surface-500">
              {request.verified_units}/{request.required_units} Units Verified
            </span>
          )}
        </div>
      </div>

      {/* Requester Donation Lifecycle Status Banner */}
      {request.display_status === 'VERIFIED' && (
        <div className="p-4 rounded-lg bg-emerald-50 border border-emerald-200 flex items-start gap-3">
          <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
          <div>
            <h4 className="text-sm font-bold text-emerald-900">Donation Officially Verified</h4>
            <p className="text-xs text-emerald-800 mt-1">
              The blood donation for this request ({request.verified_units || request.units_needed} unit(s)) has been officially verified by BloodConnect administration with hospital confirmation records.
            </p>
          </div>
        </div>
      )}

      {request.display_status === 'PARTIALLY_VERIFIED' && (
        <div className="p-4 rounded-lg bg-amber-50 border border-amber-200 flex items-start gap-3">
          <Clock className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <h4 className="text-sm font-bold text-amber-900">Partially Verified ({request.verified_units}/{request.required_units} Units)</h4>
            <p className="text-xs text-amber-800 mt-1">
              {request.verified_units} of {request.required_units} required blood units have been verified. Additional donation verification is pending completion.
            </p>
          </div>
        </div>
      )}

      {request.display_status === 'PENDING' && (
        <div className="p-4 rounded-lg bg-amber-50 border border-amber-200 flex items-start gap-3">
          <Clock className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <h4 className="text-sm font-bold text-amber-900">Donation Pending Admin Verification</h4>
            <p className="text-xs text-amber-800 mt-1">
              A blood donation visit has been recorded for this request and is currently awaiting hospital record verification by an administrator.
            </p>
          </div>
        </div>
      )}

      {request.display_status === 'REJECTED' && (
        <div className="p-4 rounded-lg bg-red-50 border border-red-200 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
          <div>
            <h4 className="text-sm font-bold text-red-900">Donation Attempt Not Verified</h4>
            <p className="text-xs text-red-800 mt-1">
              The donation attempt could not be confirmed by hospital records. Please review other donor responses below to arrange a replacement donation.
            </p>
          </div>
        </div>
      )}

      {request.display_status === 'MATCHED' && (
        <div className="p-4 rounded-lg bg-blue-50 border border-blue-200 flex items-start gap-3">
          <Users className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
          <div>
            <h4 className="text-sm font-bold text-blue-900">Donor Matched — Awaiting Hospital Visit</h4>
            <p className="text-xs text-blue-800 mt-1">
              You have accepted a donor for this request. Please coordinate with the donor using the contact details below to visit the hospital.
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <Card className="p-6">
            <div className="flex items-start gap-4 mb-6 pb-6 border-b border-surface-200">
              <div className="w-12 h-12 rounded-full bg-primary-100 flex items-center justify-center">
                <FileText className="w-6 h-6 text-primary-600" />
              </div>
              <div className="flex-1">
                <div className="flex justify-between">
                  <h2 className="text-xl font-bold text-surface-900">{request.patient_name}</h2>
                  <Badge color="primary">{request.blood_group}</Badge>
                </div>
                <div className="flex items-center gap-2 mt-2 text-surface-600 text-sm">
                  <Activity className="w-4 h-4" />
                  <span className="capitalize">Urgency: {request.urgency}</span>
                  <span className="mx-2">•</span>
                  <span>{request.units_needed} Units Needed</span>
                </div>
              </div>
            </div>
            
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 text-sm">
              <div>
                <h4 className="font-semibold text-surface-400 text-xs uppercase tracking-wider mb-2">Blood Needed At</h4>
                <div className="flex items-start gap-2 text-surface-700 font-medium">
                  <MapPin className="w-4 h-4 mt-0.5 text-surface-400" />
                  <div>
                    <p>{request.hospital_name}</p>
                    {request.hospital_address && <p className="text-surface-600 font-normal">{request.hospital_address}</p>}
                    <p>{request.city}</p>
                  </div>
                </div>
              </div>
              <div>
                <h4 className="font-semibold text-surface-700 mb-2">Timeline & Contact</h4>
                {request.expires_at && (
                  <div className="flex items-center gap-2 text-surface-600 mb-2">
                    <Clock className="w-4 h-4 text-surface-400" />
                    <div>
                      <span className="text-xs text-surface-400 font-semibold uppercase tracking-wider block">Blood Needed By</span>
                      <span className={`font-medium ${request.status === 'expired' ? 'text-red-600' : 'text-surface-700'}`}>
                        {new Date(request.expires_at).toLocaleString()}
                      </span>
                    </div>
                  </div>
                )}
                <div className="flex items-center gap-2 text-surface-600 mb-2">
                  <Calendar className="w-4 h-4 text-surface-400" />
                  <span>Required date: {new Date(request.required_date).toLocaleDateString()}</span>
                </div>
                <div className="text-surface-600">
                  <span className="font-medium">Phone:</span> {request.contact_phone}
                </div>
              </div>
            </div>
            {request.description && (
              <div className="mt-6 pt-6 border-t border-surface-200 text-sm">
                <h4 className="font-semibold text-surface-700 mb-2">Additional Information</h4>
                <p className="text-surface-600">{request.description}</p>
              </div>
            )}
          </Card>

          <Card className="p-6">
            <div className="flex items-center justify-between gap-2 mb-4 flex-wrap">
              <h3 className="text-lg font-bold text-surface-900 flex items-center gap-2">
                <Droplet className="w-5 h-5 text-primary-500" /> Blood Centre Matching &amp; Reservations
              </h3>
              <Badge color="info">
                Routing: {(request.routing_mode || 'blood_centre_first').replace(/_/g, ' ').toUpperCase()}
              </Badge>
            </div>

            {reservations.length > 0 && (
              <div className="mb-5 space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-surface-500">Your Centre Reservations</h4>
                {reservations.map((resv) => (
                  <div key={resv.id} className="p-4 rounded-lg border border-surface-200 bg-surface-50 flex flex-col gap-2">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-surface-900">
                          Reservation #{resv.id} • {resv.centre_name || `Centre #${resv.centre_id}`}
                        </span>
                        {resv.centre_status === 'approved' && (
                          <Badge color="success">
                            <ShieldCheck className="w-3 h-3 mr-1 inline" /> Verified &amp; Approved
                          </Badge>
                        )}
                        <Badge color={
                          resv.status === 'issued' || resv.status === 'reserved' ? 'success' :
                          resv.status === 'partially_issued' ? 'info' :
                          resv.status === 'pending_centre' ? 'warning' : 'error'
                        }>
                          {resv.status === 'pending_centre' && resv.is_confirmed
                            ? 'CONFIRMED BY CENTRE (AWAITING STOCK RESERVATION)'
                            : resv.status.replace(/_/g, ' ').toUpperCase()}
                        </Badge>
                      </div>
                      <span className="text-xs text-surface-500">
                        {resv.created_at ? new Date(resv.created_at).toLocaleString() : ''}
                      </span>
                    </div>
                    {(resv.centre_address || resv.centre_city || resv.centre_state) && (
                      <p className="text-xs text-surface-600 flex items-center gap-1.5">
                        <MapPin className="w-3.5 h-3.5 text-surface-400 shrink-0" />
                        {[resv.centre_address, resv.centre_city, resv.centre_state].filter(Boolean).join(', ')}
                      </p>
                    )}
                    <div className="flex flex-wrap items-center gap-4 text-xs">
                      {resv.centre_phone && (
                        <a href={`tel:${resv.centre_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                          <Phone className="w-3.5 h-3.5" /> Call: {resv.centre_phone}
                        </a>
                      )}
                      {resv.centre_email && (
                        <a href={`mailto:${resv.centre_email}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                          <Mail className="w-3.5 h-3.5" /> Email: {resv.centre_email}
                        </a>
                      )}
                    </div>
                    <p className="text-xs text-surface-600">
                      Requested: {resv.units_requested} unit(s) • Reserved: {resv.units_reserved} • Issued: {resv.units_issued}
                    </p>
                    {resv.status === 'declined' && resv.notes && (
                      <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-md px-2.5 py-1.5">
                        Centre declined — your request remains open. {resv.notes}
                      </p>
                    )}
                    <p className="text-xs text-surface-500">
                      Fee Step: No online charge (policy pending owner approval)
                    </p>
                  </div>
                ))}
              </div>
            )}

            <h4 className="text-xs font-semibold uppercase tracking-wider text-surface-500 mb-3">
              Matching Approved Blood Centres
            </h4>
            {matchingCentres.length === 0 ? (
              <p className="text-sm text-surface-500">
                No other approved blood centres currently have usable matching stock. Eligible donors are notified automatically according to priority fallback timing (Normal: 20 min, Urgent: 15 min, Critical: Immediate parallel).
              </p>
            ) : (
              <div className="space-y-3">
                {matchingCentres.map((centre) => {
                  const alreadySelected = reservations.some(
                    (r) => r.centre_id === centre.centre_id && ['pending_centre', 'reserved', 'partially_issued'].includes(r.status)
                  );
                  return (
                    <div key={centre.centre_id} className="p-4 rounded-lg border border-surface-200 bg-white flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-semibold text-surface-900">{centre.centre_name}</span>
                          <Badge color="success">
                            <ShieldCheck className="w-3 h-3 mr-1 inline" /> Verified &amp; Approved
                          </Badge>
                          {centre.same_city && <Badge color="info">Same City</Badge>}
                          <Badge color="primary">{centre.usable_units} Usable Unit(s) • {(request.component || 'whole_blood').toUpperCase()}</Badge>
                        </div>
                        <p className="text-xs text-surface-600 flex items-center gap-1.5">
                          <MapPin className="w-3.5 h-3.5 text-surface-400 shrink-0" />
                          {centre.address}, {centre.city}{centre.state ? `, ${centre.state}` : ''}
                        </p>
                        <div className="flex flex-wrap items-center gap-4 text-xs pt-0.5">
                          {centre.contact_phone && (
                            <a href={`tel:${centre.contact_phone}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                              <Phone className="w-3.5 h-3.5" /> Call: {centre.contact_phone}
                            </a>
                          )}
                          {centre.email && (
                            <a href={`mailto:${centre.email}`} className="inline-flex items-center gap-1 text-primary-700 font-semibold hover:underline">
                              <Mail className="w-3.5 h-3.5" /> Email: {centre.email}
                            </a>
                          )}
                        </div>
                      </div>
                      {request.status === 'open' && !alreadySelected && (
                        <Button
                          size="sm"
                          onClick={() => {
                            setSelectedCentre(centre);
                            setReserveUnits(Math.min(request.units_needed || 1, centre.usable_units || 1));
                          }}
                        >
                          Select &amp; Reserve
                        </Button>
                      )}
                      {alreadySelected && <Badge color="info">Selected</Badge>}
                    </div>
                  );
                })}
              </div>
            )}

            {actionAlert && (
              <div className={`mt-3 p-3 rounded-lg text-sm font-medium ${actionAlert.type === 'success' ? 'bg-green-50 text-green-700 border border-green-200' : 'bg-red-50 text-red-700 border border-red-200'}`}>
                {actionAlert.message}
              </div>
            )}

            {selectedCentre && (
              <form onSubmit={handleConfirmCentreReservation} className="mt-5 p-4 rounded-xl border-2 border-primary-200 bg-primary-50/40 space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-bold text-surface-900 text-sm">
                    Confirm Reservation at {selectedCentre.centre_name}
                  </h4>
                  <button type="button" onClick={() => setSelectedCentre(null)} className="text-xs text-surface-500 hover:text-surface-800 cursor-pointer">
                    Cancel
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-surface-700 mb-1">Units to Reserve *</label>
                    <input
                      type="number"
                      min={1}
                      max={Math.min(request.units_needed || 1, selectedCentre.usable_units || 1)}
                      value={reserveUnits}
                      onChange={(e) => setReserveUnits(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-surface-300 rounded-lg bg-white"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-surface-700 mb-1">Notes for Centre (optional)</label>
                    <input
                      type="text"
                      value={reserveNotes}
                      onChange={(e) => setReserveNotes(e.target.value)}
                      placeholder="e.g., Ward / patient reference"
                      className="w-full px-3 py-2 text-sm border border-surface-300 rounded-lg bg-white"
                    />
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-white border border-surface-200 text-xs text-surface-600">
                  <span className="font-semibold text-surface-800">Fee &amp; Payment Step (Placeholder):</span> ₹0 due now — no charges or payment gateway active until centre fee policy is approved.
                </div>
                <Button type="submit" size="sm" disabled={reserving}>
                  {reserving ? 'Submitting Reservation...' : 'Confirm Blood Centre Reservation'}
                </Button>
              </form>
            )}
          </Card>

          <Card className="p-6">
            <h3 className="text-lg font-bold text-surface-900 mb-4 flex items-center gap-2">
              <Users className="w-5 h-5 text-primary-500" /> Donor Responses
            </h3>
            {responses.length === 0 ? (
              <EmptyState icon={AlertCircle} title="No responses yet" description="Waiting for donors to respond to this request." />
            ) : (
              <div className="space-y-4">
                {responses.map(resp => (
                  <div key={resp.id} className="p-4 rounded-lg border border-surface-200 bg-surface-50 flex flex-col gap-4">
                    <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                      <div>
                        <div className="flex items-center gap-2">
                          <h4 className="font-semibold text-surface-900">{resp.donor?.full_name || `Donor #${resp.donor_id}`}</h4>
                          {resp.donor?.donor_profile && <Badge color="primary">{resp.donor.donor_profile.blood_group}</Badge>}
                          <Link to={`/requester/donors/${resp.donor_id}`} className="text-xs text-primary-600 hover:underline ml-2">
                            View Details
                          </Link>
                        </div>
                        <div className="text-sm text-surface-600 mt-1 flex flex-wrap gap-x-4 items-center">
                          {resp.donor?.donor_profile && <span><MapPin className="w-3 h-3 inline mr-1"/>{resp.donor.donor_profile.city}</span>}
                          {resp.donor?.donor_profile && (
                            <span className={resp.donor.donor_profile.is_available ? 'text-success-600' : 'text-surface-500'}>
                              {resp.donor.donor_profile.is_available ? 'Available' : 'Unavailable'}
                            </span>
                          )}
                          <span>Responded: {new Date(resp.responded_at).toLocaleDateString()}</span>
                        </div>
                        {resp.message && <p className="text-sm text-surface-700 mt-2 italic">"{resp.message}"</p>}
                        <div className="mt-3">
                          <StatusBadge status={resp.status === 'accepted' ? 'confirmed' : resp.status} />
                        </div>
                      </div>
                      
                      {resp.status === 'pending' && request.status === 'open' && (
                        <div className="flex gap-2 w-full sm:w-auto">
                          <Button variant="outline" size="sm" onClick={() => handleResponseAction(resp.id, 'rejected')} className="flex-1">Reject</Button>
                          <Button size="sm" onClick={() => handleResponseAction(resp.id, 'accepted')} className="flex-1">Accept Donor</Button>
                        </div>
                      )}
                      {resp.status === 'accepted' && (
                        <div className="flex gap-2 w-full sm:w-auto">
                           <span className="text-sm font-semibold text-success-600 flex items-center"><Check className="w-4 h-4 mr-1"/> Donor Confirmed</span>
                        </div>
                      )}
                    </div>
                    
                    {resp.status === 'accepted' && resp.donor && (
                      <div className="mt-2 pt-4 border-t border-surface-200">
                        <h5 className="text-sm font-semibold text-surface-900 mb-2">Contact Details</h5>
                        <div className="flex flex-wrap gap-4">
                          <a href={`tel:${resp.donor.phone}`} className="inline-flex items-center justify-center px-4 py-2 text-sm font-medium rounded-lg bg-primary-50 text-primary-700 hover:bg-primary-100 transition-colors">
                            Call Donor: {resp.donor.phone || 'N/A'}
                          </a>
                          <a href={`mailto:${resp.donor.email}`} className="inline-flex items-center justify-center px-4 py-2 text-sm font-medium rounded-lg bg-surface-100 text-surface-700 hover:bg-surface-200 transition-colors">
                            Email Donor
                          </a>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div>
          <Card className="p-6">
            <h3 className="text-lg font-bold text-surface-900 mb-4 flex items-center gap-2">
              <Activity className="w-5 h-5 text-success-500" /> Eligible Matches
            </h3>
            {matches.length === 0 ? (
              <p className="text-sm text-surface-500 text-center py-4">No currently available matching donors found.</p>
            ) : (
              <div className="space-y-3">
                {matches.map(match => (
                  <div key={match.id} className="p-3 rounded-lg border border-surface-200 flex justify-between items-center">
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium text-surface-900">Donor #{match.user_id}</span>
                        {match.is_same_city && (
                          <Badge color="green" className="text-[10px] py-0 px-1.5">Same City</Badge>
                        )}
                      </div>
                      <span className="text-xs text-surface-500">{match.city || 'Unknown City'}</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {match.match_type === 'EXACT' ? (
                        <Badge color="green" className="text-[10px] py-0 px-1.5">Exact</Badge>
                      ) : (
                        <Badge color="blue" className="text-[10px] py-0 px-1.5">Compatible</Badge>
                      )}
                      <Badge color="primary">{match.blood_group}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
