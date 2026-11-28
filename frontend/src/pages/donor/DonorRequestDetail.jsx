import { useState, useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { FileText, MapPin, Calendar, Activity, CheckCircle, Clock, AlertCircle, ArrowRight, ShieldAlert } from 'lucide-react';
import requestService from '../../services/requestService';
import responseService from '../../services/responseService';
import donationService from '../../services/donationService';
import donorService from '../../services/donorService';
import Card from '../../components/ui/Card';
import Badge from '../../components/ui/Badge';
import StatusBadge from '../../components/ui/StatusBadge';
import Spinner from '../../components/ui/Spinner';
import Alert from '../../components/ui/Alert';
import Button from '../../components/ui/Button';
import Textarea from '../../components/forms/Textarea';

export default function DonorRequestDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [request, setRequest] = useState(null);
  const [existingResponse, setExistingResponse] = useState(null);
  const [readiness, setReadiness] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    fetchData();
  }, [id]);

  const fetchData = async () => {
    try {
      setLoading(true);
      setError(null);
      
      const [reqRes, respRes, readinessRes] = await Promise.all([
        requestService.getRequest(id),
        responseService.getMyResponses().catch(() => ({ data: [] })),
        donorService.getReadiness().catch(() => ({ data: null }))
      ]);

      setRequest(reqRes.data);
      setReadiness(readinessRes.data || null);

      const match = respRes.data.find(r => r.request_id === parseInt(id, 10));
      if (match) setExistingResponse(match);

    } catch (err) {
      setError('Failed to fetch request details.');
    } finally {
      setLoading(false);
    }
  };

  const handleRespond = async (e) => {
    e.preventDefault();
    try {
      setSubmitting(true);
      setError(null);
      await responseService.respondToRequest(id, { message });
      setSuccess(true);
      fetchData(); // Refresh to show response
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to submit response.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleWithdrawResponse = async () => {
    if (!existingResponse) return;
    try {
      setSubmitting(true);
      setError(null);
      await responseService.updateResponse(existingResponse.id, { status: 'withdrawn' });
      fetchData();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to withdraw response.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleFinalizeDonation = async () => {
    try {
      setSubmitting(true);
      setError(null);
      await donationService.createDonation({
        donor_id: existingResponse.donor_id,
        request_id: request.id,
        blood_group: request.blood_group,
        units_donated: request.units_needed || 1,
        donation_date: new Date().toISOString().split('T')[0],
        hospital_name: request.hospital_name,
        notes: "Donation finalized via platform."
      });
      setSuccess(true);
      fetchData();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to finalize donation.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error && !request) return <Alert type="error" message={error} className="m-6" />;

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold text-surface-900">Request Details</h1>
          <p className="text-surface-500 mt-1">Review request info and submit your response</p>
        </div>
        <StatusBadge status={request.status} />
      </div>

      {success && <Alert type="success" message="Your response has been sent to the requester!" className="mb-6" />}
      {error && request && <Alert type="error" message={error} className="mb-6" />}

      <Card className="p-6">
        <div className="flex items-start gap-4 mb-6 pb-6 border-b border-surface-200">
          <div className="w-12 h-12 rounded-full bg-primary-100 flex items-center justify-center">
            <FileText className="w-6 h-6 text-primary-600" />
          </div>
          <div className="flex-1">
            <div className="flex justify-between">
              <h2 className="text-xl font-bold text-surface-900">Patient: {request.patient_name}</h2>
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
        
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 text-sm mb-6 pb-6 border-b border-surface-200">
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
            <h4 className="font-semibold text-surface-700 mb-2">Timeline</h4>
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
          </div>
        </div>
        
        {request.description && (
          <div className="mb-6 text-sm">
            <h4 className="font-semibold text-surface-700 mb-2">Additional Information</h4>
            <p className="text-surface-600">{request.description}</p>
          </div>
        )}
      </Card>

      <Card className="p-6">
        <h3 className="text-lg font-bold text-surface-900 mb-4">Your Response</h3>
        
        {existingResponse ? (
          <div className="bg-surface-50 p-4 rounded-lg border border-surface-200">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-sm font-medium text-surface-700">Status:</span>
              <StatusBadge status={existingResponse.status === 'accepted' ? 'confirmed' : existingResponse.status} />
            </div>
            <p className="text-sm text-surface-600 mb-4">
              <span className="font-medium text-surface-700">Your Message: </span>
              {existingResponse.message || 'No message provided.'}
            </p>
            {existingResponse.status === 'pending' && request.status === 'open' && (
              <div className="mt-3 pt-3 border-t border-surface-200 flex items-center justify-between gap-3 flex-wrap">
                <span className="text-xs text-surface-500">
                  While this response is pending, concurrent commitments to other requests are locked.
                </span>
                <Button variant="outline" size="sm" onClick={handleWithdrawResponse} isLoading={submitting}>
                  Withdraw Response
                </Button>
              </div>
            )}
            {existingResponse.status === 'accepted' && request.status !== 'fulfilled' && (
              <div className="mt-4 pt-4 border-t border-surface-200">
                <Alert type="success" message="The requester has confirmed you as the donor! Please proceed to the hospital to donate." className="mb-4" />
                <Button onClick={handleFinalizeDonation} isLoading={submitting} icon={CheckCircle}>
                  Finalize Donation (Mark Completed)
                </Button>
              </div>
            )}
            {request.status === 'fulfilled' && (
              <div className="mt-4 pt-4 border-t border-surface-200">
                <Alert type="success" message="This blood request is now completely fulfilled. Thank you for your life-saving donation!" />
              </div>
            )}
          </div>
        ) : request.status !== 'open' ? (
          <Alert type="info" message="This request is no longer accepting new responses." />
        ) : readiness && !readiness.is_complete ? (
          <div className="space-y-4">
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg">
              <div className="flex items-start gap-3">
                <AlertCircle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div className="flex-1">
                  <h4 className="text-sm font-semibold text-amber-900">Donor Profile Incomplete</h4>
                  <p className="text-xs text-amber-800 mt-1">
                    You must complete all required profile fields (blood group, age 18+, gender, weight 45kg+, city) before responding to blood requests.
                  </p>
                  {readiness.missing_fields?.length > 0 && (
                    <p className="text-xs text-amber-700 font-medium mt-1">
                      Missing: {readiness.missing_fields.join(', ')}
                    </p>
                  )}
                  {readiness.validation_errors?.length > 0 && (
                    <p className="text-xs text-red-600 font-medium mt-1">
                      {readiness.validation_errors.join(' ')}
                    </p>
                  )}
                  <div className="mt-3">
                    <Link to="/donor/profile">
                      <Button variant="primary" size="sm" icon={ArrowRight}>
                        Complete Your Profile
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>
            </div>
            <form onSubmit={(e) => e.preventDefault()}>
              <Textarea 
                label="Message to Requester (Optional)" 
                placeholder="Complete your profile to unlock response submission..."
                value={message}
                disabled
                rows={3}
                className="mb-4 opacity-60"
              />
              <Button type="button" disabled className="w-full sm:w-auto opacity-50 cursor-not-allowed" icon={CheckCircle}>
                Respond / Accept Request (Profile Incomplete)
              </Button>
            </form>
          </div>
        ) : readiness?.eligibility && !readiness.eligibility.is_eligible ? (
          <div className="space-y-4">
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg">
              <div className="flex items-start gap-3">
                <Clock className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div className="flex-1">
                  <h4 className="text-sm font-semibold text-amber-900">
                    {readiness.eligibility.in_cooldown
                      ? `Donation Cooldown Active (${readiness.eligibility.days_remaining} day(s) remaining)`
                      : readiness.eligibility.pending_verification
                      ? 'Donation Verification Pending'
                      : readiness.eligibility.active_commitment
                      ? 'Active Donation Commitment Exists'
                      : 'Eligibility Review Required'}
                  </h4>
                  <p className="text-xs text-amber-800 mt-1">
                    {readiness.eligibility.reasons?.[0] ||
                      'You are currently ineligible to respond to blood requests. Cooldown and safety rules apply equally to emergency requests.'}
                  </p>
                  {readiness.eligibility.next_eligible_date && readiness.eligibility.in_cooldown && (
                    <p className="text-xs text-amber-900 font-semibold mt-1.5">
                      Next eligible date: {new Date(`${readiness.eligibility.next_eligible_date}T00:00:00`).toLocaleDateString()}
                    </p>
                  )}
                  <div className="mt-3 flex gap-2">
                    <Link to="/donor/dashboard">
                      <Button variant="outline" size="sm">
                        View Cooldown Status
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>
            </div>
            <form onSubmit={(e) => e.preventDefault()}>
              <Textarea 
                label="Message to Requester (Optional)" 
                placeholder="Donation safety rules prevent responding right now..."
                value={message}
                disabled
                rows={3}
                className="mb-4 opacity-60"
              />
              <Button type="button" disabled className="w-full sm:w-auto opacity-50 cursor-not-allowed" icon={CheckCircle}>
                Respond / Accept Request (Eligibility Blocked)
              </Button>
            </form>
          </div>
        ) : readiness && !readiness.is_available ? (
          <div className="space-y-4">
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg">
              <div className="flex items-start gap-3">
                <ShieldAlert className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div className="flex-1">
                  <h4 className="text-sm font-semibold text-amber-900">Marked as Unavailable</h4>
                  <p className="text-xs text-amber-800 mt-1">
                    Your profile is complete, but you are currently marked as unavailable for donations. Enable your availability to respond to this request.
                  </p>
                  <div className="mt-3">
                    <Link to="/donor/profile">
                      <Button variant="outline" size="sm">
                        Update Availability
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>
            </div>
            <form onSubmit={(e) => e.preventDefault()}>
              <Textarea 
                label="Message to Requester (Optional)" 
                placeholder="Enable availability to unlock response submission..."
                value={message}
                disabled
                rows={3}
                className="mb-4 opacity-60"
              />
              <Button type="button" disabled className="w-full sm:w-auto opacity-50 cursor-not-allowed" icon={CheckCircle}>
                Respond / Accept Request (Unavailable)
              </Button>
            </form>
          </div>
        ) : (
          <form onSubmit={handleRespond}>
            <Textarea 
              label="Message to Requester (Optional)" 
              placeholder="Let them know when you can reach the hospital, etc."
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              rows={3}
              className="mb-4"
            />
            <Button type="submit" isLoading={submitting} className="w-full sm:w-auto" icon={CheckCircle}>
              Respond / Accept Request
            </Button>
          </form>
        )}
      </Card>
    </div>
  );
}
