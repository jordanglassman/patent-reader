"""Hosted service diagnostics without request, credential or exception data."""
import logging


class DropAccess(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # --no-access-log clears handlers. Suppress logging.lastResort too.
        return False


class ServiceFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # No interpolated arguments, tracebacks, exception messages or stack info.
        source = record.name.split('.')[0]
        if source not in ('uvicorn', 'patent_reader'):
            source = 'runtime'
        event = 'service event'
        if record.name == 'patent_reader.eviction':
            event = 'cache maintenance'
        elif record.name == 'patent_reader.reprocess':
            event = 'offline reprocessing'
        elif record.name == 'patent_reader.cache':
            event = 'cache accounting'
        elif record.exc_info:
            event = 'service exception'
        return f'{record.levelname} {source} {event}'
