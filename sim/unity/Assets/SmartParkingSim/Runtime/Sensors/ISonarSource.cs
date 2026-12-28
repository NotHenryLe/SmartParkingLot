using System;

namespace SmartParkingSim.Sensors
{
    /// <summary>What speaks as one sonar login: ten boxes (CeilingBoxes) or a node of ten sensors (SonarNode).</summary>
    public interface ISonarSource
    {
        /// <summary>Fire every ping due by now and publish what follows from them.</summary>
        void Tick(double now, Func<double, DateTime> utcAt);
    }
}
