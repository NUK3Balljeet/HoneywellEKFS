/* Included only inside rtlsdr_read_async(), after its buffer sizes are chosen.
 * Windows acquisition transport support; original RTL/DSP/Linux code is retained.
 * libusb 1.0.30 RAW_IO submits parallel requests below WinUSB's serial queue.
 * Never silently fall back on the production Windows path. The explicit
 * diagnostic override permits a same-library A/B comparison, not navigation.
 */
#ifdef _WIN32
{
#if !defined(LIBUSB_API_VERSION) || LIBUSB_API_VERSION < 0x0100010C
#error Windows streaming requires libusb 1.0.30 or newer
#endif
    const struct libusb_version *version = libusb_get_version();
    const char *diagnostic = getenv("IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO");
    fprintf(stderr, "USB backend libusb %u.%u.%u\n",
            version->major, version->minor, version->micro);
    if (diagnostic && strcmp(diagnostic, "1") == 0) {
        r = libusb_endpoint_set_raw_io(dev->devh, 0x81, 0);
        if (r != LIBUSB_SUCCESS) {
            dev->async_status = RTLSDR_INACTIVE;
            return r;
        }
        fprintf(stderr, "DIAGNOSTIC ONLY: WinUSB RAW_IO disabled; not a navigation validation\n");
    } else {
        int supported = libusb_endpoint_supports_raw_io(dev->devh, 0x81);
        int maximum = libusb_get_max_raw_io_transfer_size(dev->devh, 0x81);
        if (supported != 1 || maximum < 512) {
            fprintf(stderr, "WinUSB RAW_IO unavailable: support=%d maximum=%d; refusing serial fallback\n",
                    supported, maximum);
            dev->async_status = RTLSDR_INACTIVE;
            return LIBUSB_ERROR_NOT_SUPPORTED;
        }
        if (dev->xfer_buf_len > (uint32_t)maximum) {
            fprintf(stderr, "WinUSB RAW_IO transfer %u exceeds supported maximum %d\n",
                    dev->xfer_buf_len, maximum);
            dev->async_status = RTLSDR_INACTIVE;
            return LIBUSB_ERROR_INVALID_PARAM;
        }
        r = libusb_endpoint_set_raw_io(dev->devh, 0x81, 1);
        if (r != LIBUSB_SUCCESS) {
            fprintf(stderr, "Cannot enable WinUSB RAW_IO: %s\n", libusb_error_name(r));
            dev->async_status = RTLSDR_INACTIVE;
            return r;
        }
        fprintf(stderr, "WinUSB RAW_IO enabled: endpoint=0x81 buffers=%u transfer_bytes=%u maximum=%d\n",
                dev->xfer_buf_num, dev->xfer_buf_len, maximum);
    }
}
#endif
