using System;
using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

namespace SmartParkingSim.Tests.Acceptance
{
    /// <summary>
    /// The acceptance run (spec 2026-10-05 section 9.2), entered by
    /// sim/unity/tools/accept_run.py with -testPlatform PlayMode and a
    /// -testFilter naming one test. Both ignore themselves unless
    /// SPL_ACCEPTANCE=1, so a stray run of every PlayMode test never connects
    /// anywhere. Addresses, secrets and the acceptance profile come from SPL_*
    /// variables, which LocalSettings reads.
    /// </summary>
    public class AcceptanceRun
    {
        private GameObject _runner;

        [TearDown]
        public void StopTheRunner()
        {
            if (_runner != null) UnityEngine.Object.Destroy(_runner);
        }

        private static void RequireAcceptance()
        {
            if (Environment.GetEnvironmentVariable("SPL_ACCEPTANCE") != "1")
                Assert.Ignore("run by sim/unity/tools/accept_run.py, which sets SPL_ACCEPTANCE=1");
        }

        private SimRunner StartRunner()
        {
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;
            _runner = new GameObject("SimRunner");
            return _runner.AddComponent<SimRunner>();
        }

        [UnityTest, Timeout(3600000)]
        public IEnumerator The_lot_runs_against_the_throwaway_stack()
        {
            RequireAcceptance();
            int seconds = int.TryParse(Environment.GetEnvironmentVariable("SPL_RUN_SECONDS"), out int s) ? s : 1200;
            SimRunner runner = StartRunner();
            double startBy = Time.realtimeSinceStartupAsDouble + 240.0;
            while (runner.State == SimRunner.RunState.Starting && Time.realtimeSinceStartupAsDouble < startBy)
                yield return null;
            Assert.AreEqual(SimRunner.RunState.Running, runner.State, runner.RefusalReason);
            Debug.Log("[accept] running");
            double end = Time.realtimeSinceStartupAsDouble + seconds;
            while (Time.realtimeSinceStartupAsDouble < end)
            {
                Assert.AreEqual(SimRunner.RunState.Running, runner.State);
                yield return null;
            }
            Debug.Log($"[accept] done: worst fps {runner.WorstFps:0.0}, {runner.NodesConnectedEver} nodes, " +
                      $"{runner.PublishedCount} messages");
            Assert.AreEqual(14, runner.NodesConnectedEver, "every simulated node connected");
            Assert.GreaterOrEqual(runner.WorstFps, 30f, "spec section 9.2 check 10");
        }

        [UnityTest, Timeout(600000)]
        public IEnumerator It_refuses_to_start_while_the_mock_publishes()
        {
            RequireAcceptance();
            SimRunner runner = StartRunner();
            double by = Time.realtimeSinceStartupAsDouble + 120.0;
            while (runner.State == SimRunner.RunState.Starting && Time.realtimeSinceStartupAsDouble < by)
                yield return null;
            Assert.AreEqual(SimRunner.RunState.Refused, runner.State);
            StringAssert.Contains("another publisher is live as", runner.RefusalReason);
        }
    }
}
