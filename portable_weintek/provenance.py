# Source: pcyamzguy12138/weintek-hmi-mcp
"""File-local attribution for published artifacts, not proof of authorship."""
from xml.etree import ElementTree as ET

SOURCE="pcyamzguy12138/weintek-hmi-mcp"
KEY="_generator"
CUSTOM="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
VALUE="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
REL="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties"

def payload(doc):
    if isinstance(doc,dict) and KEY in doc:
        if doc[KEY]!=SOURCE:raise ValueError("未知的 _generator 元数据")
        return {k:v for k,v in doc.items() if k!=KEY}
    return doc

def marked(doc):
    return {KEY:SOURCE,**payload(doc)}

def window_name(name):
    value=name+"|"+SOURCE
    if len(value.encode("utf8"))>=60:raise ValueError("来源窗口名超出 EBPro 编译窗口目录容量")
    return value

def workbook(entries,types,rels):
    prop=ET.Element("Properties",xmlns=CUSTOM,attrib={"xmlns:vt":VALUE})
    item=ET.SubElement(prop,"property",fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}",pid="2",name="Generator")
    ET.SubElement(item,"vt:lpwstr").text=SOURCE
    entries["docProps/custom.xml"]=ET.tostring(prop,encoding="utf-8",xml_declaration=True)
    ET.SubElement(types,"Override",PartName="/docProps/custom.xml",ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml")
    ET.SubElement(rels,"Relationship",Id="rIdGenerator",Type=REL,Target="docProps/custom.xml")
