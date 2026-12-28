using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class CoreTests
    {
        [Test]
        public void Plan_coordinates_map_to_the_ground_plane()
        {
            Assert.AreEqual(new Vector3(3.45f, 0f, -2.5f), LotMath.ToWorld(new Vector2(3.45f, -2.5f)));
            Assert.AreEqual(new Vector2(3.45f, -2.5f), LotMath.ToPlan(new Vector3(3.45f, 9f, -2.5f)));
            var square = new[] { new Vector2(0, 0), new Vector2(1, 0), new Vector2(1, 1), new Vector2(0, 1) };
            Assert.IsTrue(LotMath.Contains(square, new Vector2(0.5f, 0.5f)));
            Assert.IsFalse(LotMath.Contains(square, new Vector2(1.5f, 0.5f)));
        }

        [TestCase("51AB12345", "51AB-123.45")]
        [TestCase("51K12345", "51K-123.45")]
        [TestCase("51AB1234", "51AB-1234")]
        [TestCase("51K1234", "51K-1234")]
        [TestCase("59F123456", "59F1-234.56")]
        [TestCase("NOTAPLATE", "NOTAPLATE")]
        public void Plates_display_as_sp_schemas_formats_them(string norm, string display)
        {
            Assert.AreEqual(display, Plates.Format(norm));
        }

        [Test]
        public void Random_plates_follow_their_class()
        {
            var rng = new SimRandom(7);
            for (int i = 0; i < 50; i++)
            {
                string car = Plates.Random("car", rng);
                string moto = Plates.Random("motorbike", rng);
                StringAssert.IsMatch(@"^(59|51)[A-Z]\d{5}$", car);
                StringAssert.IsMatch(@"^(59|51)[A-Z][1-9]\d{5}$", moto);
            }
        }

        [Test]
        public void Draws_follow_the_weights_and_never_give_a_truck()
        {
            var rng = new SimRandom(11);
            var cars = Enumerable.Range(0, 2000).Select(_ => Draws.VehicleType("car", rng)).ToList();
            Assert.IsFalse(cars.Contains("truck"));
            int sedans = cars.Count(t => t == "sedan");
            Assert.That(sedans, Is.InRange(700, 900), "sedan is 40 % of the car mix");
            Assert.AreEqual("#F2F4F7", Draws.Hex("white"));
        }

        [Test]
        public void Uuid7_is_a_version_7_uuid_and_unique()
        {
            var ids = new HashSet<string>();
            for (int i = 0; i < 100; i++) Assert.IsTrue(ids.Add(Uuid7.NewString()));
            foreach (string id in ids)
                StringAssert.IsMatch("^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", id);
        }

        [Test]
        public void SimRandom_is_reproducible()
        {
            var a = new SimRandom(42);
            var b = new SimRandom(42);
            for (int i = 0; i < 10; i++) Assert.AreEqual(a.Exponential(12f), b.Exponential(12f));
        }

        [Test]
        public void The_config_defaults_come_from_the_generated_mix()
        {
            var config = new SimConfig();
            Assert.AreEqual(LotData.Mix.CarArrivalMeanS, config.carArrivalMeanS);
            Assert.AreEqual(LotData.Mix.ExitPlateMismatch, config.exitPlateMismatch);
            Assert.AreEqual(LotData.Mix.SwappedVehicle, config.swappedVehicle);
            Assert.AreEqual(LotData.Mix.CopiedPlate, config.copiedPlate);
            var acceptance = SimConfig.Acceptance();
            Assert.AreEqual(20f, acceptance.carArrivalMeanS);
            Assert.AreEqual(0.10f, acceptance.exitPlateMismatch, 1e-6f);
            Assert.AreEqual(0.25f, acceptance.tagOnOtherVehicle, 1e-6f);
        }

        [Test]
        public void Local_settings_take_the_file_then_the_environment_and_never_print_a_secret()
        {
            var environment = new Dictionary<string, string> { ["SPL_MQTT_PORT"] = "41883" };
            LocalSettings settings = LocalSettings.Parse(
                "{\"mqtt_host\": \"127.0.0.1\", \"mqtt_port\": 1883, \"mqtt_password\": \"pw-123456\"}",
                name => environment.TryGetValue(name, out string value) ? value : null);
            Assert.AreEqual("127.0.0.1", settings.MqttHost);
            Assert.AreEqual(41883, settings.MqttPort);
            Assert.AreEqual("pw-123456", settings.MqttPassword);
            StringAssert.DoesNotContain("pw-123456", settings.ToString());
            Assert.IsNull(settings.Profile);
            Assert.AreEqual("acceptance", LocalSettings.Parse("{}", name => name == "SPL_PROFILE" ? "acceptance" : null).Profile);

            var config = new SimConfig();
            settings.ApplyTo(config);
            Assert.AreEqual("127.0.0.1", config.mqttHost);
            Assert.AreEqual(41883, config.mqttPort);
            Assert.AreEqual(new SimConfig().randomSeed, config.randomSeed);
        }

        [Test]
        public void A_random_seed_from_the_environment_replaces_the_config_s()
        {
            LocalSettings settings = LocalSettings.Parse("{\"random_seed\": 7}", name => name == "SPL_RANDOM_SEED" ? "20261226" : null);
            SimConfig config = SimConfig.Acceptance();
            settings.ApplyTo(config);
            Assert.AreEqual(20261226, config.randomSeed);
            LocalSettings.Parse("{\"random_seed\": 7}", _ => null).ApplyTo(config);
            Assert.AreEqual(7, config.randomSeed);
        }

        [Test]
        public void The_sonar_model_is_boxes_unless_a_setting_asks_for_the_ten_sensor_nodes()
        {
            Assert.AreEqual(SonarModel.Boxes, new SimConfig().sonarModel);
            Assert.AreEqual(SonarModel.Boxes, SimConfig.Acceptance().sonarModel);
            var environment = new Dictionary<string, string> { ["SPL_SONAR"] = "nodes", ["SPL_BOX_SILENT_SHARE"] = "0.005" };
            LocalSettings settings = LocalSettings.Parse("{\"sonar\": \"boxes\", \"box_silent_share\": 0.5}",
                name => environment.TryGetValue(name, out string value) ? value : null);
            var config = new SimConfig();
            settings.ApplyTo(config);
            Assert.IsNull(settings.Problem);
            Assert.AreEqual(SonarModel.TenSensorNodes, config.sonarModel);
            Assert.AreEqual(0.005f, config.boxSilentShare, 1e-7f);
            LocalSettings.Parse("{\"sonar\": \"boxes\"}", _ => null).ApplyTo(config);
            Assert.AreEqual(SonarModel.Boxes, config.sonarModel);
        }

        [TestCase("SPL_SONAR", "node")]
        [TestCase("SPL_SONAR", "")]
        [TestCase("SPL_BOX_SILENT_SHARE", "1")]
        [TestCase("SPL_BOX_SILENT_SHARE", "-0.1")]
        [TestCase("SPL_BOX_SILENT_SHARE", "1,4 %")]
        public void A_sonar_setting_that_means_nothing_is_a_problem_and_not_the_default(string name, string value)
        {
            StringAssert.Contains(name, LocalSettings.Parse("{}", asked => asked == name ? value : null).Problem);
        }

        [Test]
        public void Topics_fill_their_templates_and_filters_match()
        {
            Assert.AreEqual("spl/v1/gate/gate-moto-in/event", MqttTopics.GateEvent("gate-moto-in"));
            Assert.AreEqual("spl/v1/zone/1/config", MqttTopics.ZoneConfig(1));
            Assert.AreEqual("spl/v1/sensor/sonar-m1/readings", MqttTopics.SensorReadings("sonar-m1"));
            Assert.IsTrue(MqttTopics.Matches("spl/v1/node/+/health", "spl/v1/node/zone-m-1/health"));
            Assert.IsTrue(MqttTopics.Matches("spl/v1/#", "spl/v1/zone/1/config"));
            Assert.IsFalse(MqttTopics.Matches("spl/v1/node/+/health", "spl/v1/node/zone-m-1/cmd"));
        }

        [Test]
        public void A_source_publishes_on_change_and_on_its_keep_alive()
        {
            var policy = new EmissionPolicy(60.0);
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 0.0), "first ever");
            Assert.IsFalse(policy.ShouldPublish("M1-01", changed: false, now: 30.0));
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: true, now: 31.0));
            Assert.IsFalse(policy.ShouldPublish("M1-01", changed: false, now: 90.0));
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 91.0), "keep-alive");
            policy.Forget("M1-01");
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 92.0), "after a dropout");
        }

        [Test]
        public void The_recording_bridge_keeps_what_was_published()
        {
            var bridge = new RecordingBridge();
            bridge.Publish("sonar-m1", "spl/v1/sensor/sonar-m1/readings", new object(), qos: 1);
            Assert.AreEqual(1, bridge.Published.Count);
            Assert.AreEqual("sonar-m1", bridge.Published[0].NodeId);
            Assert.IsTrue(bridge.IsNodeUp("sonar-m1"));
        }
    }
}
