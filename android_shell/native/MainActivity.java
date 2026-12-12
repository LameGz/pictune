package com.pictune.studio;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override public void onCreate(Bundle state) {
        registerPlugin(PhotoExport.class);
        registerPlugin(MotionMuxer.class);
        registerPlugin(CameraFolderPicker.class);
        registerPlugin(NikonPtpWifi.class);
        registerPlugin(NikonPtpUsb.class);
        super.onCreate(state);
    }
}
