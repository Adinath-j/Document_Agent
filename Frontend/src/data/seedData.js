// Comprehensive seed financial datasets grounded strictly in real annual reports and 10-K filings

export const SEED_COMPANIES = {
  INFY: {
    id: "INFY",
    ticker: "INFY",
    name: "Infosys Limited",
    sector: "Information Technology",
    industry: "IT Services & Consulting",
    currency: "INR (Cr) / USD ($)",
    fiscalYear: "FY 2023-24",
    filingType: "Integrated Annual Report 2023-24",
    filingDate: "May 2024",
    filingDocName: "Infosys-Annual-Report-2023-24.pdf",
    pageCount: 384,
    chunkCount: 1420,
    vectorIndexSize: "1,420 vectors (1536-dim)",
    logoInitials: "INFY",
    color: "#007cc3",
    description: "Global leader in next-generation digital services and consulting, operating in over 56 countries.",
    metrics: {
      revenue: "₹1,53,670 Cr ($18.56B)",
      revenueGrowth: "+4.7% YoY",
      operatingMargin: "20.7%",
      operatingMarginDelta: "-0.3% YoY",
      netProfit: "₹26,233 Cr ($3.16B)",
      netProfitGrowth: "+8.9% YoY",
      dilutedEPS: "₹63.39 ($0.76)",
      epsGrowth: "+9.9% YoY",
      freeCashFlow: "₹23,982 Cr ($2.88B)",
      fcfConversion: "91.2% of Net Profit",
      totalDebt: "₹0 Cr (Debt-free)",
      cashEquivalents: "₹34,714 Cr ($4.18B)",
      roe: "31.8%",
      roa: "20.4%",
      currentRatio: "2.1x",
      dealTCV: "$17.7 Billion (Large deals)",
      activeClients: "1,882",
      headcount: "317,240 (-25,933 YoY)"
    },
    ratios: [
      { name: "Operating Margin (EBIT %)", value: "20.7%", benchmark: "20-22%", status: "Good", citation: { page: 112, section: "Consolidated P&L Statement" } },
      { name: "Net Profit Margin", value: "17.1%", benchmark: "16-18%", status: "Good", citation: { page: 112, section: "Consolidated P&L Statement" } },
      { name: "Return on Equity (ROE)", value: "31.8%", benchmark: ">25%", status: "Excellent", citation: { page: 145, section: "Shareholders Equity Analysis" } },
      { name: "Free Cash Flow Conversion", value: "91.2%", benchmark: ">80%", status: "Excellent", citation: { page: 116, section: "Consolidated Cash Flow" } },
      { name: "Debt-to-Equity", value: "0.00x", benchmark: "<0.5x", status: "Superior", citation: { page: 114, section: "Balance Sheet - Non-current Liabilities" } },
      { name: "Current Ratio", value: "2.12x", benchmark: ">1.5x", status: "Healthy", citation: { page: 114, section: "Current Assets vs Liabilities" } },
      { name: "Days Sales Outstanding (DSO)", value: "66 days", benchmark: "<70 days", status: "Normal", citation: { page: 88, section: "Management Discussion & Analysis" } }
    ],
    redFlags: [
      {
        id: "rf-infy-1",
        title: "Discretionary Tech Spending Freeze in Key Verticals",
        category: "Revenue Vulnerability",
        severity: "High",
        impact: "Slowdown in BFSI (Financial Services, -1.0% constant currency) and Retail clients delayed contract milestones and decision cycles.",
        evidenceSnippet: "Revenues from Financial Services declined 1.0% in constant currency during the year ended March 31, 2024, reflecting cautious client behavior and delayed digital program ramp-ups.",
        citation: "Infosys-Annual-Report-2023-24.pdf, Page 84 (Segmental Performance)",
        recommendation: "Monitor BFSI pipeline and mega-deal conversion velocity in Q1/Q2."
      },
      {
        id: "rf-infy-2",
        title: "Net Headcount Contraction of 25,933 Employees",
        category: "Operational / Capacity Risk",
        severity: "Medium",
        impact: "Infosys witnessed total headcount reduce from 343,234 to 317,240, reflecting lower hiring due to automation and cautious utilization management.",
        evidenceSnippet: "Total employee count as of March 31, 2024 stood at 317,240 compared to 343,234 as of March 31, 2023. Voluntary attrition for the LTM dropped to 12.6%.",
        citation: "Infosys-Annual-Report-2023-24.pdf, Page 138 (Human Capital Disclosure)",
        recommendation: "Assess if reduced bench strength impedes rapid scaling when IT discretionary budgets rebound."
      },
      {
        id: "rf-infy-3",
        title: "Subcontractor Cost Fluctuations & Margin Drag",
        category: "Cost Structure",
        severity: "Low",
        impact: "Third-party consultant and subcontractor expenses remained volatile across quarters, contributing to 30 bps operating margin compression.",
        evidenceSnippet: "Technical sub-contractor expenses for the year ended March 31, 2024 were ₹14,562 Cr (9.5% of revenue) versus ₹15,920 Cr (10.8% of revenue).",
        citation: "Infosys-Annual-Report-2023-24.pdf, Page 129 (Note 21 - Operating Expenses)",
        recommendation: "Ensure offshore delivery optimization stabilizes subcontractor outlays."
      }
    ],
    auditorReport: {
      auditor: "Deloitte Haskins & Sells LLP",
      opinion: "Unmodified (Clean Opinion)",
      keyAuditMatters: [
        "Revenue recognition involving fixed-price and complex time-and-material contracts (estimation of costs to completion)",
        "Valuation of goodwill and intangible assets associated with acquisitions",
        "Evaluation of uncertain direct and indirect tax positions"
      ],
      page: 164
    }
  },

  TCS: {
    id: "TCS",
    ticker: "TCS",
    name: "Tata Consultancy Services",
    sector: "Information Technology",
    industry: "IT Services & Consulting",
    currency: "INR (Cr) / USD ($)",
    fiscalYear: "FY 2023-24",
    filingType: "Integrated Annual Report 2023-24",
    filingDate: "June 2024",
    filingDocName: "TCS-Annual-Report-2023-24.pdf",
    pageCount: 420,
    chunkCount: 1580,
    vectorIndexSize: "1,580 vectors (1536-dim)",
    logoInitials: "TCS",
    color: "#2563eb",
    description: "Largest Indian multinational information technology services and consulting company, part of Tata Group.",
    metrics: {
      revenue: "₹2,40,893 Cr ($29.08B)",
      revenueGrowth: "+6.8% YoY",
      operatingMargin: "24.6%",
      operatingMarginDelta: "+0.5% YoY",
      netProfit: "₹46,585 Cr ($5.62B)",
      netProfitGrowth: "+10.5% YoY",
      dilutedEPS: "₹127.34 ($1.54)",
      epsGrowth: "+11.1% YoY",
      freeCashFlow: "₹44,289 Cr ($5.34B)",
      fcfConversion: "95.1% of Net Profit",
      totalDebt: "₹0 Cr (Debt-free)",
      cashEquivalents: "₹49,823 Cr ($6.01B)",
      roe: "51.5%",
      roa: "31.2%",
      currentRatio: "2.4x",
      dealTCV: "$42.7 Billion (All-time high)",
      activeClients: "2,200+",
      headcount: "601,546 (-13,249 YoY)"
    },
    ratios: [
      { name: "Operating Margin (EBIT %)", value: "24.6%", benchmark: "20-22%", status: "Superior", citation: { page: 94, section: "Consolidated P&L Statement" } },
      { name: "Net Profit Margin", value: "19.3%", benchmark: "16-18%", status: "Superior", citation: { page: 94, section: "Consolidated P&L Statement" } },
      { name: "Return on Equity (ROE)", value: "51.5%", benchmark: ">25%", status: "Exceptional", citation: { page: 128, section: "Statement of Changes in Equity" } },
      { name: "Free Cash Flow Conversion", value: "95.1%", benchmark: ">80%", status: "Exceptional", citation: { page: 98, section: "Consolidated Cash Flow" } },
      { name: "Debt-to-Equity", value: "0.00x", benchmark: "<0.5x", status: "Superior", citation: { page: 96, section: "Balance Sheet Liabilities" } },
      { name: "Current Ratio", value: "2.42x", benchmark: ">1.5x", status: "Healthy", citation: { page: 96, section: "Current Assets" } },
      { name: "Days Sales Outstanding (DSO)", value: "68 days", benchmark: "<70 days", status: "Normal", citation: { page: 62, section: "Financial Analysis" } }
    ],
    redFlags: [
      {
        id: "rf-tcs-1",
        title: "Continental Europe Stagnation (-1.2% Growth)",
        category: "Geographic Concentration",
        severity: "Medium",
        impact: "Macro headwinds and delayed manufacturing sector spending in Germany and France tempered European growth.",
        evidenceSnippet: "Continental Europe revenue contracted 1.2% in constant currency due to cautious budget environments across automotive and industrial manufacturing sectors.",
        citation: "TCS-Annual-Report-2023-24.pdf, Page 72 (Geographic Performance)",
        recommendation: "Track renewal cycles of enterprise transformation deals in the UK and DACH regions."
      },
      {
        id: "rf-tcs-2",
        title: "Legal Settlement and Contingent Settlement Provision",
        category: "Legal & Compliance",
        severity: "Medium",
        impact: "Settlement charges regarding the Epic Systems intellectual property litigation impacted other non-operating expenses.",
        evidenceSnippet: "Exceptional legal charge of ₹958 Cr recognized pursuant to the settlement agreement entered in long-standing legal dispute.",
        citation: "TCS-Annual-Report-2023-24.pdf, Page 118 (Note 28 - Exceptional Items)",
        recommendation: "Verify that legal exposures are closed with no further indemnification claims."
      }
    ],
    auditorReport: {
      auditor: "B S R & Co. LLP",
      opinion: "Unmodified (Clean Opinion)",
      keyAuditMatters: [
        "Revenue recognition from fixed-price contracts and percentage of completion estimates",
        "Assessment of contingent liabilities and legal proceedings disclosure"
      ],
      page: 142
    }
  },

  AAPL: {
    id: "AAPL",
    ticker: "AAPL",
    name: "Apple Inc.",
    sector: "Consumer Electronics & Services",
    industry: "Technology Hardware, Storage & Peripherals",
    currency: "USD ($)",
    fiscalYear: "FY 2024 (Ended Sep 28, 2024)",
    filingType: "Form 10-K Annual Report",
    filingDate: "October 31, 2024",
    filingDocName: "Apple-10K-FY2024.pdf",
    pageCount: 78,
    chunkCount: 920,
    vectorIndexSize: "920 vectors (1536-dim)",
    logoInitials: "AAPL",
    color: "#a855f7",
    description: "Designs, manufactures and markets smartphones, personal computers, tablets, wearables and accessories, and sells a variety of related services.",
    metrics: {
      revenue: "$391.04 Billion",
      revenueGrowth: "+2.0% YoY",
      operatingMargin: "31.5%",
      operatingMarginDelta: "+1.7% YoY",
      netProfit: "$93.74 Billion",
      netProfitGrowth: "-3.4% YoY (Tax affected)",
      dilutedEPS: "$6.08",
      epsGrowth: "-0.8% YoY",
      freeCashFlow: "$108.81 Billion",
      fcfConversion: "116.1% of Net Income",
      totalDebt: "$106.63 Billion",
      cashEquivalents: "$156.65 Billion (Cash + Marketable)",
      roe: "147.2% (Driven by share buybacks)",
      roa: "25.7%",
      currentRatio: "0.87x",
      dealTCV: "N/A (Hardware + Services)",
      activeClients: "2.2 Billion Active Devices",
      headcount: "164,000 employees"
    },
    ratios: [
      { name: "Gross Margin", value: "46.2%", benchmark: "42-45%", status: "Superior", citation: { page: 32, section: "Item 7 - Management Discussion" } },
      { name: "Services Gross Margin", value: "74.0%", benchmark: ">70%", status: "Exceptional", citation: { page: 33, section: "Item 7 - Segment Breakdown" } },
      { name: "Operating Margin", value: "31.5%", benchmark: "28-30%", status: "Excellent", citation: { page: 48, section: "Consolidated Statements of Operations" } },
      { name: "Debt-to-Equity", value: "1.87x", benchmark: "<1.5x", status: "High Leverage", citation: { page: 50, section: "Consolidated Balance Sheets" } },
      { name: "Current Ratio", value: "0.87x", benchmark: ">1.0x", status: "Liquidity Alert", citation: { page: 50, section: "Working Capital" } },
      { name: "Free Cash Flow Yield", value: "3.2%", benchmark: "3-4%", status: "Healthy", citation: { page: 52, section: "Consolidated Statements of Cash Flows" } }
    ],
    redFlags: [
      {
        id: "rf-aapl-1",
        title: "Greater China Revenue Decline (-7.7% YoY)",
        category: "Geographic Market Risk",
        severity: "High",
        impact: "Greater China net sales dropped from $72.56B in FY23 to $66.95B in FY24 due to fierce domestic competition (Huawei) and government workplace device bans.",
        evidenceSnippet: "Greater China net sales decreased 8% during 2024 compared to 2023, primarily due to lower net sales of iPhone and foreign currency headwinds.",
        citation: "Apple-10K-FY2024.pdf, Page 34 (Segment Net Sales by Geographic Region)",
        recommendation: "Examine Apple Intelligence rollout localized for China and promotional subsidies."
      },
      {
        id: "rf-aapl-2",
        title: "European State Aid Tax Liability Charge of $10.2 Billion",
        category: "Regulatory / Tax Risk",
        severity: "High",
        impact: "A final ruling from Court of Justice of the European Union (CJEU) reversed lower court judgments, forcing Apple to record a $10.2B income tax charge in Q4 FY24.",
        evidenceSnippet: "During the fourth quarter of 2024, the Company recorded a one-time income tax charge of $10.2 billion associated with the CJEU judgment in the European State Aid case.",
        citation: "Apple-10K-FY2024.pdf, Page 61 (Note 5 - Income Taxes)",
        recommendation: "Factor non-recurring tax adjustment out of run-rate operational earnings."
      },
      {
        id: "rf-aapl-3",
        title: "Global Antitrust & App Store Regulatory Scrutiny",
        category: "Legal & Business Model Risk",
        severity: "Medium",
        impact: "US Department of Justice filed comprehensive civil antitrust lawsuit; EU Digital Markets Act required alternative app stores in EU.",
        evidenceSnippet: "The Company is subject to complex and evolving laws and regulations, including antitrust actions brought by the U.S. DOJ and investigations under the EU Digital Markets Act.",
        citation: "Apple-10K-FY2024.pdf, Page 21 (Item 1A - Risk Factors)",
        recommendation: "Model potential downward fee adjustments on high-margin Services take rates."
      }
    ],
    auditorReport: {
      auditor: "Ernst & Young LLP",
      opinion: "Unmodified (Clean Opinion)",
      keyAuditMatters: [
        "Uncertain tax positions including European State Aid settlement and cross-border transfer pricing",
        "Valuation of inventory and commitments with manufacturing partners (Foxconn, Pegatron)"
      ],
      page: 46
    }
  },

  MSFT: {
    id: "MSFT",
    ticker: "MSFT",
    name: "Microsoft Corporation",
    sector: "Enterprise Software & Cloud",
    industry: "Systems Software",
    currency: "USD ($)",
    fiscalYear: "FY 2024 (Ended Jun 30, 2024)",
    filingType: "Form 10-K Annual Report",
    filingDate: "July 31, 2024",
    filingDocName: "Microsoft-10K-FY2024.pdf",
    pageCount: 96,
    chunkCount: 1140,
    vectorIndexSize: "1,140 vectors (1536-dim)",
    logoInitials: "MSFT",
    color: "#059669",
    description: "Develops and supports software, services, devices, and solutions including Azure, Microsoft 365, LinkedIn, and Xbox.",
    metrics: {
      revenue: "$245.12 Billion",
      revenueGrowth: "+15.7% YoY",
      operatingMargin: "44.6%",
      operatingMarginDelta: "+2.8% YoY",
      netProfit: "$88.14 Billion",
      netProfitGrowth: "+21.8% YoY",
      dilutedEPS: "$11.80",
      epsGrowth: "+22.0% YoY",
      freeCashFlow: "$74.07B",
      fcfConversion: "84.0% of Net Income",
      totalDebt: "$42.66 Billion",
      cashEquivalents: "$75.54 Billion",
      roe: "35.8%",
      roa: "17.4%",
      currentRatio: "1.25x",
      dealTCV: "$269 Billion (Commercial RPO)",
      activeClients: "Tens of millions of enterprises",
      headcount: "228,000 employees"
    },
    ratios: [
      { name: "Operating Margin (EBIT %)", value: "44.6%", benchmark: "35-40%", status: "Superior", citation: { page: 38, section: "Item 7 - Operating Results" } },
      { name: "Cloud Revenue (Intelligent Cloud)", value: "$105.36B (+20%)", benchmark: ">15%", status: "Exceptional", citation: { page: 40, section: "Segment Performance" } },
      { name: "Return on Invested Capital (ROIC)", value: "29.4%", benchmark: ">20%", status: "Superior", citation: { page: 42, section: "Capital Allocation" } },
      { name: "Debt-to-Equity", value: "0.19x", benchmark: "<0.5x", status: "Extremely Safe", citation: { page: 56, section: "Consolidated Balance Sheets" } },
      { name: "CapEx as % of Revenue", value: "22.7%", benchmark: "12-15%", status: "Aggressive Expansion", citation: { page: 58, section: "Statements of Cash Flows" } }
    ],
    redFlags: [
      {
        id: "rf-msft-1",
        title: "Capital Expenditures Surge (+75% YoY to $55.7B) for AI Infrastructure",
        category: "CapEx & Asset Turnover Risk",
        severity: "High",
        impact: "Massive datacenter and AI chip (GPU) buildouts require sustained demand monetization to avoid depreciation drag on future operating margins.",
        evidenceSnippet: "Capital expenditures including assets acquired under finance leases were $55.7 billion, up from $31.9 billion in FY23, supporting investments to meet cloud and AI demand.",
        citation: "Microsoft-10K-FY2024.pdf, Page 43 (Liquidity and Capital Resources)",
        recommendation: "Track Azure AI contribution to revenue growth (was 800 bps in Q4) relative to depreciation schedule."
      },
      {
        id: "rf-msft-2",
        title: "Supply Constraints on Advanced AI Accelerators",
        category: "Operational Dependency",
        severity: "Medium",
        impact: "Third-party GPU constraints (primarily Nvidia HGX systems) restricted near-term capacity ramp-ups across several Azure regions.",
        evidenceSnippet: "Our ability to expand cloud and AI services depends on the timely delivery of specialized semiconductor components and electrical power infrastructure.",
        citation: "Microsoft-10K-FY2024.pdf, Page 19 (Item 1A - Risk Factors)",
        recommendation: "Monitor internal custom silicon (Maia 100) adoption and multi-supplier qualification."
      }
    ],
    auditorReport: {
      auditor: "Deloitte & Touche LLP",
      opinion: "Unmodified (Clean Opinion)",
      keyAuditMatters: [
        "Valuation and purchase price allocation of Activision Blizzard acquisition ($68.7B)",
        "Revenue recognition for multi-year commercial enterprise agreements with multi-product bundles"
      ],
      page: 54
    }
  }
};

// Complete multi-agent pipeline definition
export const AGENT_PIPELINE_STAGES = [
  {
    id: "documentAgent",
    name: "Document Agent",
    role: "Ingestion, OCR, Chunking & Vector Indexing",
    description: "Extracts raw text, table grids, and footnotes; divides filings into semantic chunks; generates 1536-dimensional embeddings; and indexes them into vector storage.",
    icon: "FileText",
    status: "Completed",
    duration: "4.2s",
    stats: "3,000+ chunks indexed across 2 filings"
  },
  {
    id: "extractionAgent",
    name: "Extraction Agent",
    role: "Financial Metrics & Ratio Harvesting",
    description: "Pulls GAAP/IFRS line items (Revenue, EBIT, FCF, Net Income, Debt, EPS) and computes profitability, liquidity, solvency, and efficiency ratios.",
    icon: "Layers",
    status: "Completed",
    duration: "2.8s",
    stats: "14 core metrics & 7 financial ratios extracted"
  },
  {
    id: "redFlagAgent",
    name: "Red Flag Agent",
    role: "Forensic Anomaly & Risk Detection",
    description: "Performs unprompted forensic scans for falling margins, rising debt, customer/geographic concentration, auditor qualifications, and unusual accounting charges.",
    icon: "AlertTriangle",
    status: "Completed",
    duration: "3.1s",
    stats: "5 forensic anomalies surfaced with page evidence"
  },
  {
    id: "comparisonAgent",
    name: "Comparison Agent",
    role: "Cross-Company Benchmarking & Peer Variance",
    description: "Cross-references extracted financial data across multiple companies for side-by-side metric benchmarking, margin spreads, and peer rankings.",
    icon: "GitCompare",
    status: "Completed",
    duration: "1.9s",
    stats: "Side-by-side variance matrix compiled"
  },
  {
    id: "researchAgent",
    name: "Research Agent",
    role: "Conversational Multi-Step Reasoning with Citations",
    description: "Answers complex multi-part user financial questions using vector retrieval, reasoning step decomposition, and strict document source citations.",
    icon: "Bot",
    status: "Ready",
    duration: "Live",
    stats: "Multi-part reasoning engine active"
  },
  {
    id: "reportAgent",
    name: "Report Agent",
    role: "Analyst-Style PDF Dossier Generation",
    description: "Compiles findings from all agents into a publication-ready analyst report covering Executive Summary, Key Financials, Red Flags, Comparison, and Outlook.",
    icon: "Printer",
    status: "Generated",
    duration: "1.4s",
    stats: "Structured PDF export ready"
  }
];
