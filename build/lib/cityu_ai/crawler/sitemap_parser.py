import gzip
import logging
import xml.etree.ElementTree as ET
from io import BytesIO
from urllib.parse import urljoin, urlparse
import hashlib
import requests
import requests.exceptions

logger = logging.getLogger(__name__)


def _make_request(url: str) -> requests.Response:
    """统一HTTP请求配置"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
    }
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    return response


def parse_sitemap_index(xml_content: str) -> list[str]:
    """解析sitemapindex.xml，返回子站点地图URL列表"""
    namespaces = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    root = ET.fromstring(xml_content)
    urls = []
    for sitemap in root.findall('ns:sitemap', namespaces):
        loc = sitemap.find('ns:loc', namespaces)
        if loc is not None and loc.text:
            urls.append(loc.text.strip())
    return urls


def extract_pdf_urls_from_sitemap(xml_content: str) -> list[str]:
    """从单个站点地图中提取PDF URL"""
    namespaces = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    root = ET.fromstring(xml_content)
    pdf_urls = []
    for url in root.findall('ns:url', namespaces):
        loc = url.find('ns:loc', namespaces)
        if loc is not None and loc.text:
            url_text = loc.text.strip()
            if url_text.lower().endswith('.pdf'):
                pdf_urls.append(url_text)
    return pdf_urls


def download_and_extract_gz(url: str) -> str:
    """下载.gz文件并解压返回内容，处理可能的非gzip响应"""
    response = _make_request(url)
    data = response.content
    
    # 检查是否是有效的gzip文件（前2字节应该是0x1f 0x8b）
    if len(data) >= 2 and data[0] == 0x1f and data[1] == 0x8b:
        try:
            with gzip.open(BytesIO(data), 'rt', encoding='utf-8') as f:
                return f.read()
        except gzip.BadGzipFile as e:
            # 可能是损坏的gzip文件
            raise gzip.BadGzipFile(f"Invalid gzip file from {url}: {e}")
    else:
        # 不是gzip文件，可能是普通文本/HTML
        # 尝试解码为文本
        try:
            text = data.decode('utf-8')
            # 检查是否是HTML错误页面
            if '<!DOCTYPE' in text or '<html' in text.lower():
                raise ValueError(f"Server returned HTML instead of gzip file from {url}")
            # 可能是未压缩的XML
            return text
        except UnicodeDecodeError:
            raise ValueError(f"Response from {url} is neither valid gzip nor UTF-8 text")


def derive_page_id(pdf_url: str) -> str:
    """从PDF URL生成page_id（SHA1哈希前10位）"""
    canonical = pdf_url.strip().rstrip('/')
    digest = hashlib.sha1(canonical.encode('utf-8')).hexdigest()[:10]
    return f"pdf-{digest}"


def load_sitemap_manifest(sitemap_path: str, limit: int = 50) -> list[tuple[str, str]]:
    """
    加载站点地图清单，返回(page_id, pdf_url)列表
    
    Args:
        sitemap_path: sitemapindex.xml文件路径或URL
        limit: 限制处理的PDF数量
    """
    # 读取主站点地图
    try:
        if sitemap_path.startswith('http'):
            response = _make_request(sitemap_path)
            root_xml = response.text
        else:
            with open(sitemap_path, 'r', encoding='utf-8') as f:
                root_xml = f.read()
    except (requests.exceptions.RequestException, OSError) as e:
        logger.error(f"Failed to load sitemap from {sitemap_path}: {e}")
        return []
    
    try:
        sitemap_urls = parse_sitemap_index(root_xml)
    except ET.ParseError as e:
        logger.error(f"Failed to parse sitemap index XML: {e}")
        return []
    
    all_pdf_urls = []
    
    # 如果sitemap_urls为空，可能是普通的urlset sitemap文件
    if not sitemap_urls:
        try:
            pdf_urls = extract_pdf_urls_from_sitemap(root_xml)
            all_pdf_urls.extend(pdf_urls)
        except ET.ParseError as e:
            logger.error(f"Failed to parse as either sitemap index or urlset: {e}")
            return []
        # 直接处理PDF URLs，跳过子站点地图循环
        # 生成page_id
        result = []
        for pdf_url in all_pdf_urls[:limit]:
            page_id = derive_page_id(pdf_url)
            result.append((page_id, pdf_url))
        return result
    
    # 处理每个子站点地图
    for sitemap_url in sitemap_urls:
        try:
            if sitemap_url.endswith('.gz'):
                xml_content = download_and_extract_gz(sitemap_url)
            else:
                parsed = urlparse(sitemap_url)
                if parsed.scheme in ('http', 'https'):
                    response = _make_request(sitemap_url)
                    xml_content = response.text
                else:
                    # 本地文件路径或file:// URL
                    if parsed.scheme == 'file':
                        file_path = parsed.path
                    else:
                        file_path = sitemap_url
                    with open(file_path, 'r', encoding='utf-8') as f:
                        xml_content = f.read()
            
            pdf_urls = extract_pdf_urls_from_sitemap(xml_content)
            all_pdf_urls.extend(pdf_urls)
            
            if len(all_pdf_urls) >= limit:
                all_pdf_urls = all_pdf_urls[:limit]
                break
                
        except (requests.exceptions.RequestException, ET.ParseError, gzip.BadGzipFile, OSError, ValueError) as e:
            logger.warning(f"Failed to process {sitemap_url}: {e}")
            continue
    
    # 生成page_id
    result = []
    for pdf_url in all_pdf_urls[:limit]:
        page_id = derive_page_id(pdf_url)
        result.append((page_id, pdf_url))
    
    return result