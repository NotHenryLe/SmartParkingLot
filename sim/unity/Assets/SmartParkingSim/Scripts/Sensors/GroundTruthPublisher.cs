using System.Collections;
using System.Text;
using Newtonsoft.Json;
using SmartParkingSim.Core;
using SmartParkingSim.Vehicles;
using UnityEngine;
using UnityEngine.Networking;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Publishes what is really in each slot — FR-10.1.
    ///
    /// Over the REST API, not MQTT, and that is deliberate. Ground truth is an
    /// assertion by a person about reality; the MQTT tree is for devices
    /// reporting what their sensors think. Letting a device publish ground truth
    /// would put the thing being measured in charge of the measurement.
    ///
    /// So the simulator authenticates as an operator and posts observations the
    /// same way someone with a tablet would. It happens to be right every time,
    /// because it is the only component that knows.
    ///
    /// Every row lands with sim=true, and the evaluation endpoints exclude
    /// simulated data unless explicitly asked (include_sim), so the report's
    /// headline numbers stay clean per doc 05 §7.
    /// </summary>
    public class GroundTruthPublisher : MonoBehaviour
    {
        public SimConfig config;
        public TrafficDirector traffic;

        [Header("Platform API")]
        public string apiUrl = "http://localhost:8000";
        [Tooltip("An operator-role account. Create one with: docker compose exec backend python -m scripts.create_user simulator operator")]
        public string username = "simulator";
        public string password = "";

        private string _accessToken;

        private void Start()
        {
            config = SimConfig.Resolve(config);
            if (!config.publishGroundTruth) { enabled = false; return; }
            if (string.IsNullOrEmpty(password))
            {
                Debug.LogWarning(
                    "[GroundTruth] no password set; ground truth will not be published. " +
                    "Create an operator account and fill it in on the GroundTruthPublisher component.");
                enabled = false;
                return;
            }
            StartCoroutine(Run());
        }

        private IEnumerator Run()
        {
            yield return Login();
            if (_accessToken == null) yield break;

            var wait = new WaitForSeconds(config.groundTruthIntervalS);
            var slots = LotLayout.AllSlots(config);
            int cursor = 0;

            while (true)
            {
                yield return wait;

                // One slot per interval, round-robin. A burst of ten identical
                // timestamps would be a poor model of someone walking the lot,
                // and would cluster the observations in a way that flatters the
                // accuracy figures.
                var slot = slots[cursor % slots.Count];
                cursor++;

                yield return Post(slot.Code, traffic.TrueState(slot.Code));
            }
        }

        private IEnumerator Login()
        {
            string body = JsonConvert.SerializeObject(new { username, password });
            using var request = new UnityWebRequest($"{apiUrl}/api/v1/auth/login", "POST")
            {
                uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(body)),
                downloadHandler = new DownloadHandlerBuffer(),
            };
            request.SetRequestHeader("Content-Type", "application/json");
            yield return request.SendWebRequest();

            if (request.result != UnityWebRequest.Result.Success)
            {
                Debug.LogWarning($"[GroundTruth] login failed: {request.error}. " +
                                 "Ground truth will not be published.");
                yield break;
            }

            var token = JsonConvert.DeserializeObject<TokenResponse>(request.downloadHandler.text);
            _accessToken = token?.access_token;
            Debug.Log("[GroundTruth] authenticated; publishing observations.");
        }

        private IEnumerator Post(string slotCode, string state)
        {
            string body = JsonConvert.SerializeObject(new
            {
                slot_code = slotCode,
                state,
                note = "unity simulation",
            });

            using var request = new UnityWebRequest($"{apiUrl}/api/v1/evaluation/ground_truth", "POST")
            {
                uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(body)),
                downloadHandler = new DownloadHandlerBuffer(),
            };
            request.SetRequestHeader("Content-Type", "application/json");
            request.SetRequestHeader("Authorization", $"Bearer {_accessToken}");
            yield return request.SendWebRequest();

            if (request.responseCode == 401)
            {
                // The access token expires; get another rather than going quiet.
                _accessToken = null;
                yield return Login();
            }
            else if (request.result != UnityWebRequest.Result.Success)
            {
                Debug.LogWarning($"[GroundTruth] {slotCode} rejected: {request.error}");
            }
        }

        private class TokenResponse
        {
            public string access_token = null;
        }
    }
}
