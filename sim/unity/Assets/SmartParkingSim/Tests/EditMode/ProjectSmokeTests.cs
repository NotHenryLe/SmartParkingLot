using Newtonsoft.Json;
using NUnit.Framework;
using SmartParkingSim.Bridge;

namespace SmartParkingSim.Tests
{
    public class ProjectSmokeTests
    {
        [Test]
        public void A_generated_dto_serialises_with_its_wire_names()
        {
            string json = JsonConvert.SerializeObject(new NodeHealth { node_id = "sonar-m1", online = true });
            StringAssert.Contains("\"node_id\":\"sonar-m1\"", json);
            StringAssert.Contains("\"online\":true", json);
        }
    }
}
