using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// The few REST calls the simulation makes: the reset, the lot plan, a release, ground truth. Each but
    /// the lot plan authenticates with the simulator's SIM_CONTROL_TOKEN, never a user's login.
    /// </summary>
    public sealed class PlatformApi : IDisposable
    {
        /// <summary>The simulator's ground-truth route: its token marks every row sim=true.</summary>
        public const string GroundTruthPath = "/api/internal/sim/ground_truth";

        private const string LeftToSweep = "the previous run's sessions are left to the backend's hourly sweep";

        private const double ReleaseTimeoutS = 5.0;

        private readonly HttpClient _http = new HttpClient { Timeout = TimeSpan.FromSeconds(30) };
        private readonly string _base;

        public PlatformApi(string apiUrl)
        {
            _base = apiUrl.TrimEnd('/');
        }

        /// <summary>
        /// POST /api/internal/sim/reset retires the sessions whichever simulator ran
        /// before left open. Retried only while the request cannot reach the
        /// backend; never after one it may have run (spec 2026-09-26 section 4.5).
        /// Returns the line to log.
        /// </summary>
        public async Task<string> ResetPreviousRunAsync(string simControlToken, double retryS, CancellationToken cancel)
        {
            if (string.IsNullOrEmpty(simControlToken)) return $"no SIM_CONTROL_TOKEN: {LeftToSweep}";
            while (true)
            {
                var request = new HttpRequestMessage(HttpMethod.Post, $"{_base}/api/internal/sim/reset");
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", simControlToken);
                try
                {
                    using HttpResponseMessage response = await _http.SendAsync(request, cancel);
                    string body = await response.Content.ReadAsStringAsync();
                    switch ((int)response.StatusCode)
                    {
                        case 200: return $"retired the previous run's sessions: {body}";
                        case 401: return $"SIM_CONTROL_TOKEN does not match the backend's: {LeftToSweep}";
                        case 404: return $"the backend has no SIM_CONTROL_TOKEN: {LeftToSweep}";
                        default: return $"retiring the previous run's sessions failed with HTTP {(int)response.StatusCode}: {LeftToSweep}";
                    }
                }
                catch (HttpRequestException exc) when (NeverArrived(exc))
                {
                    Debug.Log($"[sim] waiting for the backend to retire the previous run's sessions ({exc.InnerException?.Message})");
                    await Task.Delay(TimeSpan.FromSeconds(retryS), cancel);
                }
                catch (Exception exc) when (!cancel.IsCancellationRequested)
                {
                    return $"retiring the previous run's sessions failed ({exc.GetType().Name}): {LeftToSweep}";
                }
            }
        }

        /// <summary>What an HTTP status from /api/internal/sim/release means to the simulated guard.</summary>
        public static string ReleaseOutcome(int status) => status switch
        {
            200 => "released",
            409 => "already",
            _ => "failed",
        };

        /// <summary>
        /// POST /api/internal/sim/release: the simulated guard asks the backend to release the vehicle
        /// held at an exit (plan 4d, R11). Returns "released", "already" (a 409: released already,
        /// or marked the wrong vehicle) or "failed"; never throws, because the journey's own hold
        /// timeout is the fallback.
        /// </summary>
        public async Task<string> RequestReleaseAsync(string simControlToken, string gateId, string cardUid,
                                                      CancellationToken cancel)
        {
            if (string.IsNullOrEmpty(simControlToken))
            {
                Debug.LogWarning($"[sim] no SIM_CONTROL_TOKEN: cannot release card {cardUid} at {gateId}");
                return "failed";
            }
            try
            {
                string body = JsonConvert.SerializeObject(new { gate_id = gateId, card_uid = cardUid });
                var request = new HttpRequestMessage(HttpMethod.Post, $"{_base}/api/internal/sim/release")
                {
                    Content = new StringContent(body, Encoding.UTF8, "application/json"),
                };
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", simControlToken);
                using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancel);
                timeout.CancelAfter(TimeSpan.FromSeconds(ReleaseTimeoutS));
                using HttpResponseMessage response = await _http.SendAsync(request, timeout.Token);
                int status = (int)response.StatusCode;
                string outcome = ReleaseOutcome(status);
                if (outcome == "released") Debug.Log($"[sim] released card {cardUid} at {gateId}");
                else if (outcome == "already")
                {
                    // Released already, or an operator marked the vehicle wrong: the body says which.
                    string reason = await response.Content.ReadAsStringAsync();
                    Debug.Log($"[sim] card {cardUid} at {gateId} was not released: {reason}");
                }
                else Debug.LogWarning($"[sim] release of card {cardUid} at {gateId} failed with HTTP {status}");
                return outcome;
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] release of card {cardUid} at {gateId} failed ({exc.GetType().Name})");
                return "failed";
            }
        }

        /// <summary>Wait until GET /api/public/lot-plan lists every simulated bay (the database is seeded).</summary>
        public async Task WaitForLotAsync(IReadOnlyCollection<string> codes, double checkS, CancellationToken cancel)
        {
            while (true)
            {
                try
                {
                    string json = await _http.GetStringAsync($"{_base}/api/public/lot-plan");
                    var present = new HashSet<string>(JObject.Parse(json)["slots"].Select(s => (string)s["code"]));
                    int missing = codes.Count(code => !present.Contains(code));
                    if (missing == 0)
                    {
                        Debug.Log($"[sim] the lot plan has all {codes.Count} bays");
                        return;
                    }
                    Debug.LogWarning($"[sim] the database is not seeded with the current lot ({missing} of {codes.Count} " +
                                     "bays missing); run: docker compose exec backend python -m scripts.seed");
                }
                catch (HttpRequestException exc)
                {
                    Debug.Log($"[sim] waiting for the backend ({exc.Message})");
                }
                catch (TaskCanceledException) when (!cancel.IsCancellationRequested)
                {
                    // HttpClient's 30 s timeout, not Play stopping.
                    Debug.Log("[sim] waiting for the backend (no answer within 30 s)");
                }
                await Task.Delay(TimeSpan.FromSeconds(checkS), cancel);
            }
        }

        /// <summary>The body of a ground-truth post: the bay, its state and when the change was seen, in UTC.</summary>
        public static string GroundTruthBody(string code, string state, DateTime ts) =>
            JsonConvert.SerializeObject(new
            {
                slot_code = code,
                state,
                ts = ts.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture),
            });

        /// <summary>
        /// POST /api/internal/sim/ground_truth (FR-10.1): the backend stores it with sim=true, so it stays out
        /// of the comparison study unless include_sim=true asks for it, as every simulated sensor event does.
        /// </summary>
        public async Task PostGroundTruthAsync(string simControlToken, string code, string state, DateTime ts)
        {
            var request = new HttpRequestMessage(HttpMethod.Post, _base + GroundTruthPath)
            {
                Content = new StringContent(GroundTruthBody(code, state, ts), Encoding.UTF8, "application/json"),
            };
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", simControlToken);
            using HttpResponseMessage response = await _http.SendAsync(request);
            if (response.StatusCode != HttpStatusCode.Created)
                Debug.LogWarning($"[sim] ground truth for {code} was refused with HTTP {(int)response.StatusCode}");
        }

        public void Dispose() => _http.Dispose();

        /// <summary>The request never reached the backend: nothing listening, or no such host.</summary>
        private static bool NeverArrived(HttpRequestException exc) =>
            exc.InnerException is SocketException
            || exc.InnerException is WebException web
               && (web.Status == WebExceptionStatus.ConnectFailure || web.Status == WebExceptionStatus.NameResolutionFailure);
    }
}
