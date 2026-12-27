//! The signal state of one connected video source (section 3.6). Plain data; parsing is in `signal_parse`.

use crate::timing::Timing;

macro_rules! word_enum {
    ($(#[$m:meta])* $name:ident { $($(#[$vm:meta])* $v:ident = $w:literal),+ $(,)? }) => {
        $(#[$m])*
        #[derive(Clone, Copy, Debug, PartialEq, Eq)]
        pub enum $name { $($(#[$vm])* $v),+ }
        impl $name {
            /// Every value.
            pub const ALL: &'static [Self] = &[$(Self::$v),+];
            /// The word used in files.
            #[must_use]
            pub const fn word(self) -> &'static str { match self { $(Self::$v => $w),+ } }
            /// The value written as `word`.
            #[must_use]
            pub fn parse(word: &str) -> Option<Self> { Self::ALL.iter().copied().find(|v| v.word() == word) }
            /// The accepted words, for error messages.
            #[must_use]
            pub fn words() -> String { Self::ALL.iter().map(|v| v.word()).collect::<Vec<_>>().join(", ") }
        }
    };
}

word_enum!(
    /// Pixel format.
    Format { /** RGB. */ Rgb = "rgb", /** YCbCr 4:4:4. */ Ycbcr444 = "ycbcr444",
        /** YCbCr 4:2:2. */ Ycbcr422 = "ycbcr422", /** YCbCr 4:2:0. */ Ycbcr420 = "ycbcr420" }
);
word_enum!(
    /// Colorimetry.
    Colorimetry { /** BT.601. */ Bt601 = "bt601", /** BT.709. */ Bt709 = "bt709", /** BT.2020. */ Bt2020 = "bt2020",
        /** sRGB. */ Srgb = "srgb", /** Adobe RGB. */ AdobeRgb = "adobe_rgb" }
);
word_enum!(
    /// Quantization range.
    Range { /** Full range. */ Full = "full", /** Limited range. */ Limited = "limited",
        /** The default of the format (AVI quantization field 0 / YCC limited). */ Default = "default" }
);
word_enum!(
    /// HDR signalling (flags only).
    Hdr { /** None. */ None = "none", /** Static metadata, EOTF 2. */ Hdr10 = "hdr10",
        /** Hybrid log gamma, EOTF 3. */ Hlg = "hlg", /** A flag: HDMI raises the vendor `InfoFrame` received bit. */ DolbyVisionFlag = "dolby_vision_flag" }
);
word_enum!(
    /// Variable refresh kind.
    VrrKind { /** None. */ None = "none", /** Vendor frame based. */ Freesync = "freesync",
        /** HDMI VRR flag. */ HdmiVrrFlag = "hdmi_vrr_flag", /** A flag only. */ GsyncCompat = "gsync_compat" }
);
word_enum!(
    /// Audio kind.
    AudioKind { /** No audio. */ None = "none", /** Linear PCM. */ Lpcm = "lpcm", /** Compressed. */ Nonpcm = "nonpcm" }
);

/// Variable refresh.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Vrr {
    /// Kind.
    pub kind: VrrKind,
    /// Lowest refresh of the range.
    pub min_hz: f64,
    /// Highest refresh of the range.
    pub max_hz: f64,
}

/// Audio carried on the link.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Audio {
    /// Kind.
    pub kind: AudioKind,
    /// Channels (2 to 8; 0 for none).
    pub channels: u8,
    /// Sample rate in kHz (0 for none).
    pub rate_khz: u32,
}

/// What a source sends. `protected` is the "source marks content protected" flag: shown, serialised, never lowered.
#[derive(Clone, Debug, PartialEq)]
pub struct SignalState {
    /// Timing.
    pub timing: Timing,
    /// Pixel format.
    pub format: Format,
    /// Bits per component: 6, 8, 10, 12 or 16.
    pub depth: u8,
    /// Colorimetry.
    pub colorimetry: Colorimetry,
    /// Range.
    pub range: Range,
    /// HDR.
    pub hdr: Hdr,
    /// VRR.
    pub vrr: Vrr,
    /// Audio.
    pub audio: Audio,
    /// HDMI scrambling.
    pub scrambling: bool,
    /// Flag only: the source marks its content protected. No register, no content, no authentication.
    pub protected: bool,
}

impl SignalState {
    /// A state with the defaults (RGB, 8 bit, BT.709, full range, no HDR, VRR or audio) around `timing`.
    #[must_use]
    pub fn new(timing: Timing) -> Self {
        Self {
            timing,
            format: Format::Rgb,
            depth: 8,
            colorimetry: Colorimetry::Bt709,
            range: Range::Full,
            hdr: Hdr::None,
            vrr: Vrr { kind: VrrKind::None, min_hz: 0.0, max_hz: 0.0 },
            audio: Audio { kind: AudioKind::None, channels: 0, rate_khz: 0 },
            scrambling: false,
            protected: false,
        }
    }

    /// The fields that differ from the defaults and so would need a consumer: `(field, value)` pairs for warnings.
    #[must_use]
    pub fn non_default_fields(&self) -> Vec<(&'static str, String)> {
        let base = Self::new(self.timing.clone());
        let mut out = Vec::new();
        let mut add = |name: &'static str, differs: bool, value: String| {
            if differs {
                out.push((name, value));
            }
        };
        add("format", self.format != base.format, self.format.word().to_owned());
        add("depth", self.depth != base.depth, self.depth.to_string());
        add("colorimetry", self.colorimetry != base.colorimetry, self.colorimetry.word().to_owned());
        add("range", self.range != base.range, self.range.word().to_owned());
        add("hdr", self.hdr != base.hdr, self.hdr.word().to_owned());
        add("vrr", self.vrr.kind != VrrKind::None, self.vrr.kind.word().to_owned());
        add("audio", self.audio.kind != AudioKind::None, self.audio.kind.word().to_owned());
        add("scrambling", self.scrambling, "true".to_owned());
        out
    }
}
