
#ifndef RTLSDR_EXPORT_H
#define RTLSDR_EXPORT_H

#ifdef RTLSDR_STATIC_DEFINE
#  define RTLSDR_EXPORT
#  define RTLSDR_NO_EXPORT
#else
#  ifndef RTLSDR_EXPORT
#    ifdef rtlsdr_EXPORTS
        /* We are building this library */
#      define RTLSDR_EXPORT __declspec(dllexport)
#    else
        /* We are using this library */
#      define RTLSDR_EXPORT __declspec(dllimport)
#    endif
#  endif

#  ifndef RTLSDR_NO_EXPORT
#    define RTLSDR_NO_EXPORT 
#  endif
#endif

#ifndef RTLSDR_DEPRECATED
#  define RTLSDR_DEPRECATED __declspec(deprecated)
#endif

#ifndef RTLSDR_DEPRECATED_EXPORT
#  define RTLSDR_DEPRECATED_EXPORT RTLSDR_EXPORT RTLSDR_DEPRECATED
#endif

#ifndef RTLSDR_DEPRECATED_NO_EXPORT
#  define RTLSDR_DEPRECATED_NO_EXPORT RTLSDR_NO_EXPORT RTLSDR_DEPRECATED
#endif

/* NOLINTNEXTLINE(readability-avoid-unconditional-preprocessor-if) */
#if 0 /* DEFINE_NO_DEPRECATED */
#  ifndef RTLSDR_NO_DEPRECATED
#    define RTLSDR_NO_DEPRECATED
#  endif
#endif

#endif /* RTLSDR_EXPORT_H */
