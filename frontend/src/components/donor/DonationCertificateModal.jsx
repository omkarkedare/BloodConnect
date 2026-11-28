import { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { 
  X, 
  Printer, 
  Award, 
  Droplets, 
  Heart, 
  ShieldCheck, 
  Calendar, 
  Building2, 
  CheckCircle2,
  FileText
} from 'lucide-react';
import donationService from '../../services/donationService';
import Spinner from '../ui/Spinner';
import Alert from '../ui/Alert';
import Button from '../ui/Button';
import QRCodeSVG from '../ui/QRCodeSVG';

/**
 * Reusable Certificate Presentation Card
 * Rendered both inside the interactive modal (screen view)
 * and in an isolated portal mounted to document.body (print view).
 */
function CertificateCard({ certificate, isPrint = false }) {
  if (!certificate) return null;

  const envUrl = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_APP_URL)
    ? import.meta.env.VITE_APP_URL.replace(/\/+$/, '')
    : '';
  const backendUrl = certificate.verification_url && /^https?:\/\//i.test(certificate.verification_url)
    ? certificate.verification_url
    : '';
  const baseUrl = envUrl || (typeof window !== 'undefined' ? window.location.origin : '');
  const verificationUrl = envUrl
    ? `${envUrl}/verify-certificate/${encodeURIComponent(certificate.certificate_id)}`
    : (backendUrl || `${baseUrl}/verify-certificate/${encodeURIComponent(certificate.certificate_id)}`);
  const centreName = certificate.centre_name || certificate.hospital_name || 'Authorized Blood Centre';
  const centreLocationParts = [certificate.centre_address, certificate.centre_city, certificate.centre_state].filter(Boolean);
  const centreLocationLine = centreLocationParts.join(', ');
  const formattedDate = new Date(certificate.donation_date).toLocaleDateString('en-IN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });
  const badgeStyleMap = {
    gold_donor: 'border-amber-500 bg-gradient-to-r from-amber-100 via-yellow-50 to-amber-100 text-amber-900',
    silver_donor: 'border-slate-400 bg-gradient-to-r from-slate-100 via-white to-slate-100 text-slate-800',
    bronze_donor: 'border-orange-500 bg-gradient-to-r from-orange-100 via-amber-50 to-orange-100 text-orange-900',
    first_lifesaver: 'border-red-400 bg-gradient-to-r from-red-50 via-amber-50 to-red-50 text-red-900',
  };
  const badgeStyle = badgeStyleMap[certificate.earned_badge_id] || badgeStyleMap.first_lifesaver;

  return (
    <div
      id={isPrint ? 'bloodconnect-certificate-print-card' : 'bloodconnect-certificate-card'}
      className={`relative overflow-hidden bg-gradient-to-br from-[#FFFDF7] via-white to-[#FFF5F2] rounded-xl border-8 border-double border-[#991B1B] shadow-md text-center ${
        isPrint ? 'p-4 max-w-[278mm] mx-auto' : 'p-5 sm:p-8'
      }`}
    >
      {/* Corner Red & Gold Decorative Ribbons */}
      <div className="absolute top-0 left-0 w-24 h-24 bg-gradient-to-br from-[#991B1B] via-[#B91C1C] to-transparent opacity-90 pointer-events-none" style={{ clipPath: 'polygon(0 0, 100% 0, 0 100%)' }} />
      <div className="absolute bottom-0 right-0 w-24 h-24 bg-gradient-to-tl from-[#991B1B] via-[#B91C1C] to-transparent opacity-90 pointer-events-none" style={{ clipPath: 'polygon(100% 0, 100% 100%, 0 100%)' }} />

      {/* Inner Decorative Golden Border */}
      <div className={`border-2 border-[#D97706]/60 rounded-lg relative bg-white/40 ${isPrint ? 'p-4' : 'p-5 sm:p-7'}`}>
        {/* Background Watermark Droplet */}
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none opacity-[0.04]">
          <Droplets className={`${isPrint ? 'w-72 h-72' : 'w-80 h-80'} text-red-900`} />
        </div>

        {/* Certificate Header */}
        <div className={`relative z-10 ${isPrint ? 'mb-3' : 'mb-5'}`}>
          <div className="flex flex-col sm:flex-row items-center justify-between gap-2 mb-2.5">
            <div className="hidden sm:block w-36" />
            <div className="flex items-center justify-center gap-2.5">
              <div className="w-10 h-10 rounded-full bg-gradient-to-br from-red-600 to-red-800 text-white flex items-center justify-center shadow-md border border-amber-300">
                <Heart className="w-5 h-5 fill-white" />
              </div>
              <div className="text-left">
                <div className="text-2xl font-black tracking-tight leading-none">
                  <span className="text-[#B91C1C]">Blood</span>
                  <span className="text-surface-900">Connect</span>
                </div>
                <p className="text-[10px] uppercase tracking-[0.18em] text-surface-600 font-bold mt-0.5">
                  BLOOD DONOR MANAGEMENT SYSTEM
                </p>
              </div>
            </div>
            <p className="text-xs italic font-serif font-semibold text-[#991B1B] sm:w-36 sm:text-right">
              Donate Blood... Save Lives...
            </p>
          </div>

          {/* Crimson & Gold Title Banner */}
          <div className="inline-block bg-gradient-to-r from-[#7F1D1D] via-[#B91C1C] to-[#7F1D1D] text-white px-6 sm:px-10 py-2 rounded-full border-2 border-[#F59E0B] shadow-sm">
            <h1 className={`font-serif font-bold tracking-wide ${isPrint ? 'text-xl' : 'text-lg sm:text-2xl'}`}>
              BloodConnect Appreciation Certificate
            </h1>
          </div>
          <p className="text-xs sm:text-sm italic font-serif text-surface-600 mt-2">
            Presented in recognition of voluntary blood donation
          </p>
        </div>

        {/* Presentation Subheading & Donor Name */}
        <p className="relative z-10 text-xs sm:text-sm text-surface-700 font-serif">
          This is to certify that
        </p>
        <div className={`relative z-10 border-b-2 border-[#D97706]/50 inline-block min-w-[260px] max-w-full px-6 ${
          isPrint ? 'my-1.5 py-1' : 'my-2.5 py-1.5'
        }`}>
          <h2 className={`font-extrabold font-serif text-[#1F2937] break-words ${
            isPrint ? 'text-2xl sm:text-3xl' : 'text-2xl sm:text-4xl'
          }`}>
            {certificate.donor_name}
          </h2>
        </div>

        <p className={`relative z-10 max-w-2xl mx-auto text-surface-700 font-serif ${
          isPrint ? 'text-xs my-1.5' : 'text-sm my-2'
        }`}>
          has generously donated blood on <strong className="text-surface-900">{formattedDate}</strong> at{' '}
          <strong className="text-surface-900">
            {centreName}{certificate.centre_city ? `, ${certificate.centre_city}` : ''}
          </strong>
        </p>

        {/* Verification Credentials Pill Bar */}
        <div className={`relative z-10 grid grid-cols-3 gap-3 max-w-2xl mx-auto p-3 bg-[#FFFBF2] rounded-xl border border-[#F59E0B]/40 shadow-xs text-center ${
          isPrint ? 'my-3' : 'my-4'
        }`}>
          <div>
            <span className="block text-[10px] uppercase tracking-wider text-surface-500 font-semibold">Blood Group</span>
            <span className="text-sm sm:text-base font-bold text-[#B91C1C] inline-flex items-center justify-center gap-1 mt-0.5">
              <Droplets className="w-4 h-4 fill-red-600 text-red-600" />
              {certificate.blood_group}
            </span>
          </div>
          <div className="border-x border-amber-200/70">
            <span className="block text-[10px] uppercase tracking-wider text-surface-500 font-semibold">Units Donated</span>
            <span className="text-sm sm:text-base font-bold text-surface-900 mt-0.5 block">
              {certificate.units_donated} Unit{certificate.units_donated > 1 ? 's' : ''}
            </span>
          </div>
          <div>
            <span className="block text-[10px] uppercase tracking-wider text-surface-500 font-semibold">Donation Date</span>
            <span className="text-xs sm:text-sm font-bold text-surface-900 inline-flex items-center justify-center gap-1 mt-0.5">
              <Calendar className="w-3.5 h-3.5 text-red-700" />
              {formattedDate}
            </span>
          </div>
        </div>

        <p className="relative z-10 text-xs sm:text-sm italic font-serif font-medium text-[#7F1D1D] mb-2">
          Your kindness helps save lives. Thank you for being a hero!
        </p>

        {/* Bottom Row: Issued By, Authorized By, Golden Seal + Earned Badge, QR Code */}
        <div className={`relative z-10 grid grid-cols-1 sm:grid-cols-12 gap-3 items-end border-t border-amber-300/60 ${
          isPrint ? 'pt-2.5 mt-2' : 'pt-4 mt-3'
        }`}>
          {/* Issued By (Actual Donating Blood Centre + Complete Address) */}
          <div className="sm:col-span-4 text-left text-xs space-y-0.5">
            <span className="inline-block bg-[#991B1B] text-white text-[10px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded mb-1">
              Issued By
            </span>
            <p className="font-bold text-surface-900 text-xs sm:text-sm leading-snug">{centreName}</p>
            {centreLocationLine && (
              <p className="text-[11px] text-surface-600 leading-snug flex items-start gap-1">
                <Building2 className="w-3 h-3 text-surface-400 shrink-0 mt-0.5" />
                <span>{centreLocationLine}</span>
              </p>
            )}
            <p className="text-[11px] text-surface-500 italic">In association with BloodConnect</p>
            {certificate.verification_reference && (
              <p className="font-mono text-[10px] text-[#991B1B] font-semibold">
                Ref: {certificate.verification_reference}
              </p>
            )}
          </div>

          {/* Authorized By (Centre's Medical Verifier) */}
          <div className="sm:col-span-3 text-center text-xs space-y-0.5">
            <span className="inline-block bg-[#991B1B] text-white text-[10px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded mb-1">
              Authorized By
            </span>
            <p className="font-serif font-bold text-surface-900 text-xs sm:text-sm border-b border-surface-300 pb-0.5">
              {certificate.verifier_display_name || certificate.verifier_name || 'Authorized Medical Verifier'}
            </p>
            <p className="text-[11px] font-semibold text-surface-700">Authorized Medical Verifier</p>
            <p className="text-[10px] text-surface-500 truncate" title={centreName}>{centreName}</p>
          </div>

          {/* Golden Authenticated Seal + Earned Donor Achievement Badge */}
          <div className="sm:col-span-3 flex flex-col items-center justify-center gap-1.5">
            <div className="w-16 h-16 rounded-full border-4 border-double border-amber-600 bg-gradient-to-br from-amber-100 via-yellow-50 to-amber-200 flex flex-col items-center justify-center shadow-inner">
              <ShieldCheck className="w-5 h-5 text-amber-800" />
              <span className="text-[7px] font-black uppercase tracking-tight text-amber-950 leading-tight mt-0.5">
                BloodConnect
              </span>
              <span className="text-[7px] font-bold uppercase text-amber-800 leading-tight">
                CERTIFIED
              </span>
            </div>
            {certificate.earned_badge_name && (
              <div className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border text-[10px] font-bold shadow-xs ${badgeStyle}`}>
                <Award className="w-3 h-3 shrink-0" />
                <span>{certificate.earned_badge_name}</span>
              </div>
            )}
          </div>

          {/* QR Code */}
          <div className="sm:col-span-2 flex flex-col items-center justify-center">
            <div className="p-1 bg-white rounded-lg border border-amber-300 shadow-xs">
              <QRCodeSVG
                value={verificationUrl}
                size={isPrint ? 54 : 58}
                color="#0f172a"
                title={`Scan to verify ${certificate.certificate_id}`}
              />
            </div>
            <span className="text-[9px] uppercase tracking-wider text-surface-600 font-semibold mt-0.5">
              Scan to Verify
            </span>
          </div>
        </div>

        {/* Footer: Certificate ID & Verified Indicator */}
        <div className={`relative z-10 border-t border-dotted border-amber-300/70 flex flex-col sm:flex-row items-center justify-between text-[11px] text-surface-600 font-mono gap-1 ${
          isPrint ? 'mt-2.5 pt-2' : 'mt-4 pt-2.5'
        }`}>
          <div className="flex items-center gap-1">
            <FileText className="w-3.5 h-3.5 text-surface-400" />
            <span>Certificate ID:</span>
            <strong className="text-surface-900 tracking-wider select-all">{certificate.certificate_id}</strong>
          </div>
          <span className="text-emerald-700 font-sans font-semibold flex items-center gap-1 text-[11px]">
            <CheckCircle2 className="w-3.5 h-3.5" /> Verified &amp; Authenticated
          </span>
        </div>
      </div>
    </div>
  );
}

export default function DonationCertificateModal({ donationId, isOpen, onClose }) {
  const [certificate, setCertificate] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (isOpen && donationId) {
      fetchCertificate(donationId);
    } else {
      setCertificate(null);
      setError(null);
    }
  }, [isOpen, donationId]);

  const fetchCertificate = async (id) => {
    try {
      setLoading(true);
      setError(null);
      const res = await donationService.getCertificate(id);
      setCertificate(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load donation certificate.');
    } finally {
      setLoading(false);
    }
  };

  const handlePrint = () => {
    window.print();
  };

  if (!isOpen) return null;

  return (
    <>
      {/* Scoped Print Styles for A4 Landscape Printing */}
      <style>{`
        /* Screen view: isolated print portal remains hidden */
        #bloodconnect-certificate-print-portal {
          display: none;
        }

        @media print {
          @page {
            size: A4 landscape;
            margin: 8mm;
          }

          /* Ensure body background and margins are clean */
          html, body {
            margin: 0 !important;
            padding: 0 !important;
            background: #ffffff !important;
            color: #0f172a !important;
            width: 100% !important;
            height: auto !important;
            min-height: 0 !important;
            overflow: visible !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }

          /* Hide entire React root application to avoid any overflow, clipping, or backdrop issues */
          #root {
            display: none !important;
          }

          /* Render only the isolated print portal directly inside body */
          #bloodconnect-certificate-print-portal {
            display: block !important;
            position: static !important;
            width: 100% !important;
            max-width: 278mm !important;
            margin: 0 auto !important;
            padding: 0 !important;
            box-sizing: border-box !important;
            background: #ffffff !important;
            page-break-inside: avoid !important;
            break-inside: avoid !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }

          #bloodconnect-certificate-print-card {
            box-shadow: none !important;
            page-break-inside: avoid !important;
            break-inside: avoid !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }

          .no-print {
            display: none !important;
          }
        }
      `}</style>

      {/* ── Screen Modal View (Rendered inside React App) ── */}
      <div id="bloodconnect-certificate-modal" className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4 bg-black/60 backdrop-blur-sm overflow-y-auto">
        <div className="relative w-full max-w-5xl bg-white rounded-2xl shadow-2xl overflow-hidden my-auto border border-surface-200">
          {/* Top Control Bar (Hidden on print) */}
          <div className="no-print flex items-center justify-between px-6 py-4 bg-surface-50 border-b border-surface-200">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-red-100 flex items-center justify-center">
                <Award className="w-5 h-5 text-red-600" />
              </div>
              <div>
                <h2 className="text-base font-bold text-surface-900">Official Donation Certificate</h2>
                <p className="text-xs text-surface-500">
                  {certificate ? certificate.certificate_id : 'Verification Document'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              {certificate && (
                <>
                  <a
                    href={`/verify-certificate/${encodeURIComponent(certificate.certificate_id)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-surface-100 text-surface-700 hover:bg-surface-200 border border-surface-300 transition-colors cursor-pointer"
                    title="Open public verification page"
                  >
                    <ShieldCheck className="w-4 h-4 text-emerald-600" />
                    Verify Online
                  </a>
                  <Button 
                    onClick={handlePrint}
                    icon={Printer}
                    variant="primary"
                    size="sm"
                    className="bg-red-600 hover:bg-red-700 text-white shadow-sm"
                  >
                    Print / Save as PDF
                  </Button>
                </>
              )}
              <button
                onClick={onClose}
                className="p-1.5 rounded-lg text-surface-400 hover:text-surface-700 hover:bg-surface-200 transition-colors cursor-pointer"
                title="Close modal"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
          </div>

          {/* Modal Body */}
          <div className="p-4 sm:p-6 overflow-y-auto max-h-[85vh]">
            {loading && (
              <div className="py-24 flex flex-col items-center justify-center gap-3">
                <Spinner size="lg" />
                <p className="text-sm font-medium text-surface-600">Generating verified certificate...</p>
              </div>
            )}

            {error && (
              <div className="py-12">
                <Alert type="error" message={error} className="mb-4" />
                <div className="flex justify-center">
                  <Button variant="outline" onClick={onClose}>Close Window</Button>
                </div>
              </div>
            )}

            {certificate && !loading && (
              <CertificateCard certificate={certificate} isPrint={false} />
            )}
          </div>
        </div>
      </div>

      {/* ── Isolated Print Portal (Rendered directly into document.body) ── */}
      {typeof document !== 'undefined' && certificate && !loading && createPortal(
        <div id="bloodconnect-certificate-print-portal" aria-hidden="true">
          <CertificateCard certificate={certificate} isPrint={true} />
        </div>,
        document.body
      )}
    </>
  );
}
