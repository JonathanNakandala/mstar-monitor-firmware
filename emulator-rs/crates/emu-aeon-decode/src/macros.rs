//! A small macro for enums whose variants are vendor mnemonic fragments.

/// Defines a fieldless enum with `name()` (the vendor spelling) and `from_name()`.
macro_rules! named_enum {
    ($(#[$meta:meta])* $vis:vis enum $name:ident { $($var:ident = $text:literal),+ $(,)? }) => {
        $(#[$meta])*
        #[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
        $vis enum $name {
            $(
                #[doc = concat!("The vendor mnemonic fragment `", $text, "`.")]
                $var,
            )+
        }

        impl $name {
            /// The vendor spelling of this variant.
            #[must_use]
            pub const fn name(self) -> &'static str {
                match self { $(Self::$var => $text,)+ }
            }

            /// The variant with the given vendor spelling.
            #[must_use]
            pub fn from_name(text: &str) -> Option<Self> {
                match text { $($text => Some(Self::$var),)+ _ => None }
            }
        }
    };
}

pub(crate) use named_enum;
