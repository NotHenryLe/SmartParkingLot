// Flat unlit colour, for the segmentation pass.
//
// Written in plain CG rather than pulled from the pipeline's own shader set so
// it behaves identically under the Built-in pipeline and URP. Camera.Set-
// ReplacementShader is silently ignored by URP, which is why the mask pass
// swaps materials instead; this is the material it swaps in.
//
// No lighting, no fog, no shadows: a vehicle must contribute exactly one value
// to the mask regardless of where the sun is, or the fill ratio would vary with
// time of day for reasons that have nothing to do with occupancy.
Shader "SmartParkingSim/MaskUnlit"
{
    Properties
    {
        _Color ("Colour", Color) = (1, 1, 1, 1)
    }

    SubShader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" }
        Cull Back
        ZWrite On
        ZTest LEqual
        Fog { Mode Off }

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            fixed4 _Color;

            struct appdata
            {
                float4 vertex : POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                UNITY_VERTEX_OUTPUT_STEREO
            };

            v2f vert(appdata v)
            {
                v2f o;
                UNITY_SETUP_INSTANCE_ID(v);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.pos = UnityObjectToClipPos(v.vertex);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                return _Color;
            }
            ENDCG
        }
    }

    Fallback Off
}
